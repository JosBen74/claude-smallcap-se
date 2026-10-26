"""Huvudentry för Claude Small-Cap SE."""

import argparse
import sys
from datetime import datetime

# Svenska tecken i konsolen. Både stdout och stderr, eftersom tracebacks,
# sys.exit och logging skriver till stderr.
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from rich.console import Console

from .config import get_settings
from .data.market_data import MarketData
from .data.yfinance_se import SAMPLE_TICKERS
from .data.news import get_news_summary
from .analysis.screener import Screener
from .trading.portfolio import Portfolio
from .trading.rules import RiskManager
from .reporting.daily_report import DailyReport
from .reporting.performance import PerformanceTracker
from .reporting.notifications import send_smart_report_email
from .reporting.smart_report import generate_smart_daily_report, format_smart_email
from .claude.analyst import Analyst
from .analysis.technical import TechnicalAnalysis
from .analysis.fundamental import FundamentalAnalysis
from .data.yfinance_se import get_stock_info, get_swedish_stock


console = Console()


def daily_run(**kwargs) -> None:
    """Daglig körning - uppdatera priser och kontrollera regler."""
    console.print("[bold blue]Claude Small-Cap SE - Daglig körning[/bold blue]\n")

    # Ladda portfölj
    portfolio = Portfolio()
    console.print(f"Portföljvärde: {portfolio.total_value:,.0f} SEK")

    # Uppdatera priser
    console.print("\nUppdaterar priser...")
    portfolio.update_prices()

    # Kontrollera riskregler
    risk_manager = RiskManager(portfolio)
    alerts = risk_manager.check_all()

    if alerts:
        console.print(f"\n[yellow]! {len(alerts)} alerts[/yellow]")
        for alert in alerts:
            style = "red" if alert.severity == "critical" else "yellow"
            console.print(f"  [{style}]{alert.message}[/{style}]")
    else:
        console.print("\n[green]Inga alerts[/green]")

    # Generera daglig rapport
    reporter = DailyReport(portfolio)
    market_data = MarketData()
    market_data.load_benchmark()
    benchmark_change = market_data.get_benchmark_change(1)

    report = reporter.generate(benchmark_change)
    reporter.print_report(report)

    # Spara rapport
    filepath = reporter.save_markdown(report)
    console.print(f"\n[dim]Rapport sparad: {filepath}[/dim]")

    # Spara performance snapshot
    tracker = PerformanceTracker()
    tracker.record_snapshot(
        total_value=portfolio.total_value,
        cash=portfolio.state.cash,
    )


def weekly_analysis(send_email: bool = False) -> None:
    """Veckovis djupanalys med Claude."""
    console.print("[bold blue]Claude Small-Cap SE - Veckoanalys[/bold blue]\n")

    settings = get_settings()

    # Kontrollera API-nyckel
    if not settings.anthropic_api_key:
        console.print("[red]Fel: ANTHROPIC_API_KEY saknas i .env[/red]")
        return

    # Ladda portfölj
    portfolio = Portfolio()
    portfolio.update_prices()

    # Ladda marknadsdata
    console.print("Laddar marknadsdata...")
    market_data = MarketData()
    market_data.load_benchmark()
    stocks = market_data.load_multiple(SAMPLE_TICKERS)
    console.print(f"Laddade {len(stocks)} aktier")

    # Benchmark-data
    benchmark_week = market_data.get_benchmark_change(5)
    benchmark_ytd = market_data.get_benchmark_change(252)  # ca 1 ar

    # Screena aktier
    console.print("\nScreenar kandidater...")
    screener = Screener()
    candidates = screener.get_candidates(stocks, top_n=5)
    console.print(f"Hittade {len(candidates)} kandidater\n")

    # Hämta nyheter för kandidater och portföljinnehav
    console.print("Hämtar nyheter...")
    all_tickers = [c.stock.ticker for c in candidates]
    all_tickers.extend(portfolio.state.positions.keys())
    news_summary = get_news_summary(list(set(all_tickers)), days=7)
    console.print(f"Nyhetssammanfattning klar\n")

    # Formatera portfoljsammanfattning
    portfolio_summary = _format_portfolio_summary(portfolio)

    # Formatera kandidatdata med teknisk/fundamental analys
    console.print("Analyserar kandidater (teknisk + fundamental)...")
    candidate_stocks, technical_signals = _format_candidates_data(candidates)

    # Avkastning mot faktiskt satsat kapital, inte mot det konfigurerade
    # startkapitalet. Med en verklig depå ger det senare grovt fel siffra,
    # och felet går rakt in i underlaget till Claude.
    portfolio_ytd = 0.0
    invested = portfolio.invested_capital
    if invested <= 0:
        invested = settings.initial_capital or 0
    if invested > 0:
        portfolio_ytd = ((portfolio.total_value / invested) - 1) * 100

    # Anropa Claude
    console.print("\n[bold]Skickar till Claude for djupanalys...[/bold]")
    console.print("(Detta kan ta 30-60 sekunder)\n")

    analyst = Analyst()
    try:
        result = analyst.weekly_analysis(
            portfolio_summary=portfolio_summary,
            candidate_stocks=candidate_stocks,
            omxspi_change=benchmark_week,
            benchmark_ytd=benchmark_ytd,
            portfolio_ytd=portfolio_ytd,
            technical_signals=technical_signals,
            news_summary=news_summary,
        )

        # Visa resultat
        _display_weekly_result(result)

        # Spara rapport
        _save_weekly_report(result, portfolio)

        # Skicka e-post om flagga ar satt
        if send_email:
            _send_weekly_email(result, portfolio)

    except Exception as e:
        console.print(f"[red]Fel vid Claude-analys: {e}[/red]")


def _format_portfolio_summary(portfolio: Portfolio) -> str:
    """Formatera portfoljsammanfattning for Claude."""
    lines = [
        f"Totalt varde: {portfolio.total_value:,.0f} SEK",
        f"Kassa: {portfolio.state.cash:,.0f} SEK ({portfolio.state.cash / portfolio.total_value * 100:.1f}%)",
        f"Antal positioner: {len(portfolio.state.positions)}",
        "",
        "Nuvarande positioner:",
    ]

    for ticker, pos in portfolio.state.positions.items():
        weight = pos.market_value / portfolio.total_value * 100
        lines.append(
            f"  - {ticker}: {pos.shares} st @ {pos.avg_cost:.2f} SEK "
            f"(nu: {pos.current_price:.2f} SEK, {pos.unrealized_pnl_pct:+.1f}%, vikt: {weight:.1f}%)"
        )

    return "\n".join(lines)


def _format_candidates_data(candidates) -> tuple[str, str]:
    """Formatera kandidatdata med teknisk och fundamental analys."""
    candidate_lines = []
    signal_lines = []

    for result in candidates:
        stock = result.stock
        ticker = stock.ticker

        try:
            # Hamta mer data
            info = get_stock_info(ticker)
            history = get_swedish_stock(ticker, period="3mo")

            # Teknisk analys
            ta = TechnicalAnalysis(history)
            rsi = ta.rsi() or 0
            sma20 = ta.sma(20)
            sma50 = ta.sma(50)
            trend = ta.get_trend_signal()

            # Fundamental analys
            fa = FundamentalAnalysis(info)
            val_score, val_details = fa.get_valuation_score()

            # Kursforandring
            current = history["Close"].iloc[-1]
            week_ago = history["Close"].iloc[-5] if len(history) >= 5 else current
            month_ago = history["Close"].iloc[-21] if len(history) >= 21 else current

            week_change = ((current - week_ago) / week_ago) * 100
            month_change = ((current - month_ago) / month_ago) * 100

            # Kandidatinfo
            candidate_lines.append(f"""
### {ticker} ({info.get('name', 'N/A')})
- Pris: {stock.current_price:.2f} SEK
- Market Cap: {(stock.market_cap or 0) / 1e9:.2f} MDSEK
- P/E: {stock.pe_ratio or 'N/A'}
- P/B: {info.get('pb_ratio', 'N/A')}
- ROE: {info.get('roe', 'N/A')}
- Vecka: {week_change:+.1f}%, Manad: {month_change:+.1f}%
- Varderingsscore: {val_score}/100
- Screening score: {result.score:.0f}/100
""")

            # Tekniska signaler
            signal_lines.append(
                f"- {ticker}: RSI={rsi:.0f}, Trend={trend}, "
                f"SMA20={sma20:.2f if sma20 else 'N/A'}, SMA50={sma50:.2f if sma50 else 'N/A'}"
            )

        except Exception as e:
            candidate_lines.append(f"\n### {ticker}\n- Fel vid datahamtning: {e}\n")
            signal_lines.append(f"- {ticker}: Data saknas")

    return "\n".join(candidate_lines), "\n".join(signal_lines)


def _display_weekly_result(result: dict) -> None:
    """Visa veckoanalysresultat."""
    # Nyhetssammanfattning om den finns
    if result.get("news_summary"):
        console.print("[bold cyan]NYHETSSAMMANFATTNING[/bold cyan]")
        console.print(f"  {result['news_summary']}")
        console.print()

    console.print("[bold green]KOPREKOMMODATIONER[/bold green]")
    for rec in result.get("buy_recommendations", []):
        console.print(f"  {rec['ticker']}: {rec.get('allocation_pct', 5)}% av portfolj")
        console.print(f"    Risk: {rec.get('risk_level', 'medium')}")
        console.print(f"    Motivering: {rec.get('reasoning', 'N/A')}")
        if rec.get("news_impact"):
            console.print(f"    [cyan]Nyhetspåverkan: {rec['news_impact']}[/cyan]")
        console.print()

    if result.get("sell_recommendations"):
        console.print("[bold red]SALJREKOMMENDATIONER[/bold red]")
        for rec in result["sell_recommendations"]:
            console.print(f"  {rec['ticker']}: {rec.get('action', 'sell')}")
            console.print(f"    Motivering: {rec.get('reasoning', 'N/A')}")
            if rec.get("news_impact"):
                console.print(f"    [cyan]Nyhetspåverkan: {rec['news_impact']}[/cyan]")
            console.print()

    if result.get("hold_positions"):
        console.print("[bold yellow]BEHALL[/bold yellow]")
        console.print(f"  {', '.join(result['hold_positions'])}")
        console.print()

    console.print("[bold]MARKNADSUTBLICK[/bold]")
    console.print(f"  {result.get('market_outlook', 'N/A')}")
    console.print(f"\n  Konfidensniva: {result.get('confidence_level', 'medium')}")


def _save_weekly_report(result: dict, portfolio: Portfolio) -> None:
    """Spara veckorapport till fil."""
    from pathlib import Path
    import json

    reports_dir = Path("data/reports")
    reports_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y-%m-%d")
    filepath = reports_dir / f"weekly_{timestamp}.json"

    report_data = {
        "date": timestamp,
        "portfolio_value": portfolio.total_value,
        "analysis": result,
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(report_data, f, ensure_ascii=False, indent=2)

    console.print(f"\n[dim]Rapport sparad: {filepath}[/dim]")


def _weekly_plain_text(result: dict, portfolio: Portfolio, kpi=None, watch=None) -> str:
    """Bygg en läsbar textversion av veckobrevet.

    Args:
        result: Analysresultatet.
        portfolio: Portföljen.
        kpi: Nyckeltal med jämförelse mot tidigare brev.
        watch: Bevakade bolag med kurs.

    Returns:
        Brödtext för e-postklienter som inte visar HTML.
    """

    def krona(value: float) -> str:
        """Formatera ett belopp med tecken."""
        sign = "+" if value >= 0 else "-"
        return f"{sign}{abs(value):,.0f} kr".replace(",", " ")

    lines = [
        f"Aktiebrev vecka {datetime.now().isocalendar().week}",
        f"Portföljvärde: {portfolio.total_value:,.0f} SEK".replace(",", " "),
    ]

    if kpi is not None:
        if kpi.since_last_letter is not None:
            change = kpi.since_last_letter
            lines.append(
                f"Sedan {change.since}: {krona(change.absolute)} "
                f"({change.percent:+.1f} %)"
            )
        else:
            lines.append("Sedan förra brevet: första mätningen")

        lines.append(
            f"Totalt: {krona(kpi.total_return.absolute)} "
            f"({kpi.total_return.percent:+.1f} %)"
        )

        if kpi.since_first_letter is not None:
            first = kpi.since_first_letter
            lines.append(
                f"Sedan första brevet {first.since}: "
                f"{krona(first.absolute)} ({first.percent:+.1f} %)"
            )

    lines.extend(["", "ATT GÖRA"])

    buys = result.get("buy_recommendations") or []
    sells = result.get("sell_recommendations") or []

    for rec in buys:
        allocation = rec.get("allocation_pct")
        amount = ""
        if isinstance(allocation, (int, float)) and not isinstance(allocation, bool):
            belopp = portfolio.total_value * allocation / 100
            amount = f" för cirka {belopp:,.0f} kr ({allocation:g} %)".replace(",", " ")
        lines.append(f"\nKÖP {rec.get('ticker', '')}{amount}")
        lines.append(f"  {rec.get('reasoning', '')}")

    owned = set(portfolio.state.positions)
    actual_sells = [rec for rec in sells if rec.get("ticker") in owned]
    not_owned = [rec for rec in sells if rec.get("ticker") not in owned]

    for rec in actual_sells:
        action = "SÄLJ" if str(rec.get("action", "sell")).lower() == "sell" else "MINSKA"
        lines.append(f"\n{action} {rec.get('ticker', '')}")
        lines.append(f"  {rec.get('reasoning', '')}")

    if not buys and not actual_sells:
        lines.append("\nInga åtgärder föreslås den här veckan.")

    # Bolag du inte äger kan inte säljas. De listas som avstå, aldrig som order.
    avoid = list(result.get("avoid_candidates") or []) + not_owned
    if avoid:
        lines.append("\n\nAVSTÅ (du äger inte dessa)")
        for rec in avoid:
            lines.append(f"\n{rec.get('ticker', '')}")
            lines.append(f"  {rec.get('reasoning', '')}")

    holds = result.get("hold_positions") or []
    if holds:
        lines.append(
            "\nBehåll utan ändring: " + ", ".join(str(t) for t in holds)
        )

    if watch:
        from .data.watchlist import report_text

        lines.append("\n\nBEVAKNING (du äger inte dessa)")
        for quote in watch:
            item = quote.item
            if quote.price is None:
                price = "kurs saknas"
            else:
                price = f"{quote.price:.2f} kr".replace(".", ",")
                if quote.week_change is not None:
                    price += f", vecka {quote.week_change:+.1f} %"
            lines.append(f"\n{item.ticker} {item.name}: {price}")
            for detail in (report_text(quote), item.note):
                if detail:
                    lines.append(f"  {detail}")

    if result.get("market_outlook"):
        lines.append(f"\n\nMARKNADSUTBLICK\n{result['market_outlook']}")
    if result.get("news_summary"):
        lines.append(f"\n\nVECKANS NYHETER\n{result['news_summary']}")

    lines.append(
        "\n\nUnderlaget är framtaget automatiskt och är inte finansiell "
        "rådgivning. Kontrollera kurs och belopp i Avanza innan du handlar. "
        "Uppdatera data/holdings.yaml efter att du handlat."
    )

    return "\n".join(lines)


def _collect_profiles(result: dict, portfolio: Portfolio) -> dict:
    """Hämta korta bolagsbeskrivningar för alla tickers i brevet.

    Beskrivningarna bygger på bolagens egna verksamhetsuppgifter och cachas
    i ett halvår, så det här kostar bara något den vecka ett nytt bolag
    dyker upp.

    Args:
        result: Analysresultatet.
        portfolio: Portföljen.

    Returns:
        Avbildning från ticker till beskrivning.
    """
    from .claude.analyst import Analyst
    from .data.company_profile import describe_many

    tickers = list(portfolio.state.positions)
    for key in ("buy_recommendations", "sell_recommendations", "avoid_candidates"):
        for item in result.get(key) or []:
            ticker = item.get("ticker")
            if ticker:
                tickers.append(ticker)

    console.print(f"Hämtar bolagsbeskrivningar för {len(set(tickers))} bolag...")

    try:
        return describe_many(tickers, Analyst())
    except Exception as exc:  # noqa: BLE001
        console.print(f"[yellow]Kunde inte hämta beskrivningar: {exc}[/yellow]")
        return {}


def _load_watch_quotes() -> list:
    """Läs aktiva poster i bevakningslistan och hämta deras kurser.

    Ett fel i bevakningsfilen får inte stoppa brevet. Avsnittet utelämnas
    då och felet skrivs ut i loggen.

    Returns:
        Bevakade bolag med kurs, eller tom lista.
    """
    from datetime import date

    from .data.watchlist import WatchlistError, active_items, quote_items, read_watchlist

    today = date.today()
    try:
        items = active_items(read_watchlist(), today)
    except WatchlistError as exc:
        console.print(f"[yellow]Bevakningslistan hoppas över: {exc}[/yellow]")
        return []

    if items:
        console.print(f"Hämtar kurser för {len(items)} bevakade bolag...")
    return quote_items(items, today)


def _send_weekly_email(result: dict, portfolio: Portfolio) -> None:
    """Skicka veckobrevet via e-post."""
    from .reporting.notifications import send_email_report
    from .reporting.weekly_letter import build_weekly_letter
    from .reporting.weekly_snapshots import record_and_compare

    profiles = _collect_profiles(result, portfolio)

    # Mätpunkten tas när brevet byggs, så serien följer breven och inte
    # kalendern. Hoppas en vecka över jämförs mot det brev du faktiskt fick.
    kpi = record_and_compare(portfolio)

    watch = _load_watch_quotes()

    subject, body_html = build_weekly_letter(result, portfolio, profiles, kpi, watch)
    body_text = _weekly_plain_text(result, portfolio, kpi, watch)

    if send_email_report(subject, body_text, body_html=body_html):
        console.print("[green]Veckobrevet skickat![/green]")
    else:
        console.print("[red]Kunde inte skicka e-post[/red]")


def resend_letter() -> None:
    """Bygg och skicka brevet från senast sparade analys.

    Kör ingen ny analys och kostar därför ingenting hos Claude, utöver
    eventuella bolagsbeskrivningar som saknas i cachen. Användbart när brevet
    ändrats och du vill se resultatet, eller när e-posten fastnade.
    """
    import json
    from pathlib import Path

    reports = sorted(Path("data/reports").glob("weekly_*.json"))
    if not reports:
        console.print("[red]Ingen sparad veckoanalys hittad[/red]")
        raise SystemExit(1)

    latest = reports[-1]
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        console.print(f"[red]Kunde inte läsa {latest.name}: {exc}[/red]")
        raise SystemExit(1)

    result = data.get("analysis") or {}
    if not result:
        console.print(f"[red]{latest.name} saknar analysdata[/red]")
        raise SystemExit(1)

    console.print(f"Skickar om brevet från [bold]{latest.name}[/bold]\n")

    portfolio = Portfolio()
    portfolio.update_prices()
    _send_weekly_email(result, portfolio)


def sync_holdings() -> None:
    """Läs in dina faktiska innehav från data/holdings.yaml."""
    from .trading.holdings import HOLDINGS_PATH, HoldingsError, ensure_template
    from .trading.holdings import sync_to_portfolio

    if ensure_template():
        console.print(f"[yellow]Skapade mall: {HOLDINGS_PATH}[/yellow]")
        console.print("Fyll i dina innehav och kör kommandot igen.")
        return

    portfolio = Portfolio()

    try:
        summary = sync_to_portfolio(portfolio)
    except HoldingsError as exc:
        console.print(f"[red]{exc}[/red]")
        raise SystemExit(1)

    portfolio.update_prices()

    console.print("[bold]Innehav synkade[/bold]\n")
    console.print(f"Antal innehav: {summary['count']}")
    console.print(f"Kassa: {summary['cash']:,.0f} SEK".replace(",", " "))
    console.print(
        f"Portföljvärde: {portfolio.total_value:,.0f} SEK".replace(",", " ")
    )

    if summary["added"]:
        console.print(f"[green]Tillkomna: {', '.join(summary['added'])}[/green]")
    if summary["removed"]:
        console.print(f"[yellow]Borttagna: {', '.join(summary['removed'])}[/yellow]")


def show_portfolio() -> None:
    """Visa portföljstatus."""
    portfolio = Portfolio()
    summary = portfolio.get_summary()

    console.print("[bold]Portföljöversikt[/bold]\n")
    console.print(f"Totalt värde: {summary['total_value']:,.0f} SEK")
    console.print(f"Kassa: {summary['cash']:,.0f} SEK")
    console.print(f"Antal positioner: {summary['num_positions']}")
    console.print(f"Total avkastning: {summary['total_return_pct']:+.1f}%")

    if portfolio.state.positions:
        console.print("\n[bold]Positioner[/bold]")
        for ticker, pos in portfolio.state.positions.items():
            pnl_style = "green" if pos.unrealized_pnl_pct >= 0 else "red"
            console.print(
                f"  {ticker}: {pos.shares} st @ {pos.avg_cost:.2f} SEK "
                f"([{pnl_style}]{pos.unrealized_pnl_pct:+.1f}%[/{pnl_style}])"
            )


def show_performance() -> None:
    """Visa prestandahistorik."""
    tracker = PerformanceTracker()
    summary = tracker.get_summary()

    console.print("[bold]Prestandaöversikt[/bold]\n")

    if summary.get("statistics", {}).get("message"):
        console.print(f"[dim]{summary['statistics']['message']}[/dim]")
        return

    stats = summary["statistics"]
    console.print(f"Dagar spårade: {stats['days_tracked']}")
    console.print(f"Kumulativ avkastning: {stats['current_cumulative_pct']:+.1f}%")
    console.print(f"vs Benchmark: {stats['vs_benchmark_pct']:+.1f}%")
    console.print(f"Sharpe ratio (årlig): {stats['sharpe_ratio_annualized']:.2f}")
    console.print(f"Max drawdown: {stats['max_drawdown_pct']:.1f}%")
    console.print(f"Win rate: {stats['win_rate_pct']:.0f}%")


def smart_daily(send_email: bool = False) -> None:
    """Smart daglig rapport med Claude-rekommendationer."""
    console.print("[bold blue]Claude Small-Cap SE - Smart Daglig Rapport[/bold blue]\n")

    settings = get_settings()

    if not settings.anthropic_api_key:
        console.print("[red]Varning: ANTHROPIC_API_KEY saknas - begränsade rekommendationer[/red]\n")

    # Ladda portfölj
    portfolio = Portfolio()
    console.print(f"Laddar portfölj... {len(portfolio.state.positions)} positioner\n")

    # Generera smart rapport
    console.print("Analyserar marknaden och genererar rekommendationer...")
    console.print("(Detta kan ta 1-2 minuter)\n")

    report = generate_smart_daily_report(portfolio)

    # Visa rapport
    console.print("[bold]PORTFÖLJÖVERSIKT[/bold]")
    p = report["portfolio"]
    daily_total = p.get('daily_change_sek', 0)
    daily_style = "green" if daily_total >= 0 else "red"
    console.print(f"Totalt värde: {p['total_value']:,.0f} SEK")
    console.print(f"Dagens utveckling: [{daily_style}]{daily_total:+,.0f} SEK[/{daily_style}]")
    console.print(f"Kassa: {p['cash']:,.0f} SEK")
    console.print(f"Positioner: {p['positions_value']:,.0f} SEK\n")

    console.print(f"Benchmark (OMXSPI): {report['benchmark']['daily_change']:+.1f}% idag\n")

    console.print("[bold]DINA POSITIONER[/bold]")
    for pos in report["positions"]:
        daily_pct = pos.get("daily_change_pct", 0)
        daily_sek = pos.get("daily_change_sek", 0)
        daily_style = "green" if daily_pct >= 0 else "red"
        total_style = "green" if pos["unrealized_pnl_pct"] >= 0 else "red"
        console.print(f"  {pos['ticker']}: {pos['shares']} st @ {pos['avg_cost']:.2f} -> {pos['current_price']:.2f} SEK")
        console.print(f"    Idag:  [{daily_style}]{daily_pct:+.1f}% ({daily_sek:+,.0f} SEK)[/{daily_style}]")
        console.print(f"    Totalt: [{total_style}]{pos['unrealized_pnl_pct']:+.1f}% ({pos['unrealized_pnl']:+,.0f} SEK)[/{total_style}]")

    # Rekommendationer
    recs = report["recommendations"]

    if recs["sell"]:
        console.print("\n[bold red]SÄLJREKOMMENDATIONER[/bold red]")
        for rec in recs["sell"]:
            console.print(f"  ! {rec['ticker']}: {rec['reason']}")

    if recs["buy"]:
        console.print("\n[bold green]KÖPREKOMMENDATIONER (3 smarta val)[/bold green]")
        for i, rec in enumerate(recs["buy"], 1):
            console.print(f"  {i}. {rec['ticker']} - {rec.get('name', '')}")
            console.print(f"     Pris: {rec['price']:.2f} SEK")
            console.print(f"     Anledning: {rec['reason']}")

    # Alerts
    if report["alerts"]:
        console.print("\n[bold yellow]ALERTS[/bold yellow]")
        for alert in report["alerts"]:
            console.print(f"  ! {alert['message']}")

    # Skicka e-post
    if send_email:
        console.print("\nSkickar e-postrapport...")
        if send_smart_report_email(report):
            console.print("[green]E-post skickad![/green]")
        else:
            console.print("[red]Kunde inte skicka e-post[/red]")


def main() -> None:
    """Huvudentry."""
    parser = argparse.ArgumentParser(
        description="Claude Small-Cap SE - AI-driven aktiehandel"
    )
    parser.add_argument(
        "command",
        choices=[
            "daily",
            "weekly",
            "portfolio",
            "performance",
            "smart",
            "sync-holdings",
            "letter",
        ],
        nargs="?",
        default="daily",
        help="Kommando att köra",
    )
    parser.add_argument(
        "--with-claude",
        action="store_true",
        help="Inkludera Claude-analys",
    )
    parser.add_argument(
        "--email",
        action="store_true",
        help="Skicka rapport via e-post",
    )

    args = parser.parse_args()

    if args.command == "daily":
        daily_run()
    elif args.command == "weekly":
        weekly_analysis(send_email=args.email)
    elif args.command == "portfolio":
        show_portfolio()
    elif args.command == "performance":
        show_performance()
    elif args.command == "smart":
        smart_daily(send_email=args.email)
    elif args.command == "sync-holdings":
        sync_holdings()
    elif args.command == "letter":
        resend_letter()


if __name__ == "__main__":
    main()
