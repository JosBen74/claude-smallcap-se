"""Veckobrev med rekommendationer att agera på manuellt.

Brevet läses i telefonen på söndagskvällen och utförs i Avanza på måndagen.
Designen följer av det:

* Nyckeltalen först, så att läget syns innan något annat läses.
* Åtgärderna som kort, inte som en fyrkolumnstabell. Kort bryter inte sönder
  på en 400 pixlar bred skärm.
* Belopp i kronor, inte antal aktier. Kursen hinner ändras till måndagen.
* Explicita bakgrundsfärger överallt, eftersom e-postklienter i mörkt läge
  annars inverterar delar av brevet och lämnar resten.
* Tabeller för layout, eftersom Outlook renderar div-baserade kolumner illa.

Paletten är egen och har inget med Länsstyrelsens visuella identitet att
göra. Det här är ett privat brev.

Ingen order läggs härifrån. Det är ett underlag, inte ett handelssystem.
"""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any
from urllib.parse import quote

from ..data.watchlist import WatchQuote, report_text
from ..trading.portfolio import Portfolio
from .weekly_snapshots import Change, PortfolioKPI

# Egen palett: varm gråskala med dämpad grön och röd, läsbara mot vitt.
INK = "#1c1917"
INK_SOFT = "#57534e"
INK_FAINT = "#8a827c"
RULE = "#e7e5e4"
RULE_SOFT = "#dedbd8"
PAPER = "#ffffff"
CANVAS = "#f5f5f4"
POSITIVE = "#15803d"
NEGATIVE = "#b91c1c"
CAUTION = "#a16207"
ACCENT = "#1e3a5f"

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"

ACTION_LABELS = {
    "buy": "Köp",
    "sell": "Sälj",
    "reduce": "Minska",
    "hold": "Behåll",
    "avstå": "Avstå",
}

ACTION_COLORS = {
    "buy": POSITIVE,
    "sell": NEGATIVE,
    "reduce": CAUTION,
    "hold": INK_FAINT,
    "avstå": INK_FAINT,
}

RISK_LABELS = {"low": "låg risk", "medium": "medelrisk", "high": "hög risk"}

MONTHS = [
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
]


def _esc(value: Any) -> str:
    """Escapa ett värde för HTML.

    Args:
        value: Värdet att escapa.

    Returns:
        Säker HTML-text.
    """
    return html.escape(str(value if value is not None else ""))


def _money(value: float) -> str:
    """Formatera ett belopp i kronor.

    Args:
        value: Beloppet.

    Returns:
        Formaterad sträng, till exempel "12 500 kr".
    """
    return f"{value:,.0f}".replace(",", " ") + " kr"


def _signed_money(value: float) -> str:
    """Formatera ett belopp med explicit tecken.

    Args:
        value: Beloppet.

    Returns:
        Formaterad sträng, till exempel "+1 240 kr".
    """
    sign = "+" if value >= 0 else "−"
    return f"{sign}{_money(abs(value))}"


def _signed_pct(value: float) -> str:
    """Formatera ett procenttal med explicit tecken och decimalkomma.

    Args:
        value: Procenttalet.

    Returns:
        Formaterad sträng, till exempel "+3,4 %".
    """
    sign = "+" if value >= 0 else "−"
    return f"{sign}{abs(value):.1f}".replace(".", ",") + " %"


def _tone(value: float) -> str:
    """Färg för ett tal beroende på tecken.

    Args:
        value: Talet.

    Returns:
        Färgkod.
    """
    return POSITIVE if value >= 0 else NEGATIVE


def _swedish_date(moment: datetime) -> str:
    """Formatera ett datum på svenska.

    Args:
        moment: Tidpunkten.

    Returns:
        Datum som "10 september 2026".
    """
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


def _quote_url(ticker: str) -> str:
    """Bygg en länk till aktiens sida hos Yahoo Finance.

    Yahoo används därför att det är samma källa som kursdatan i brevet, så
    en ticker som fungerar här fungerar också där. Avanzas egna URL:er kräver
    ett internt orderbook-id som inte finns i deras CSV-export.

    Args:
        ticker: Aktiens symbol, till exempel "ERIC-B.ST".

    Returns:
        Fullständig URL.
    """
    return f"https://finance.yahoo.com/quote/{quote(ticker)}"


def _ticker_link(ticker: str, size: int = 16) -> str:
    """Bygg tickern som en klickbar länk.

    Args:
        ticker: Aktiens symbol.
        size: Teckenstorlek i pixlar.

    Returns:
        HTML för länken.
    """
    if not ticker:
        return ""
    return (
        f'<a href="{_esc(_quote_url(ticker))}" '
        f'style="font-size:{size}px;font-weight:700;color:{INK};'
        f'text-decoration:none;border-bottom:1px solid {RULE}">'
        f"{_esc(ticker)}</a>"
    )


def _sub(text: str) -> str:
    """Bygg en dämpad underrad till ett belopp.

    Args:
        text: Texten.

    Returns:
        HTML för raden.
    """
    return (
        f'<div style="font-size:12px;color:{INK_FAINT};font-weight:400;'
        f'margin-top:3px">{_esc(text)}</div>'
    )


def _heading(text: str) -> str:
    """Bygg en avsnittsrubrik.

    Args:
        text: Rubriktexten.

    Returns:
        HTML för rubriken.
    """
    return (
        f'<h2 style="font-size:12px;letter-spacing:.08em;'
        f"text-transform:uppercase;color:{INK_FAINT};margin:0 0 11px;"
        f'font-weight:700">{_esc(text)}</h2>'
    )


def _kpi_cell(label: str, value: str, sub: str = "", color: str = INK) -> str:
    """Bygg en cell i nyckeltalspanelen.

    Args:
        label: Rubrik över talet.
        value: Talet, som HTML.
        sub: Förtydligande under talet.
        color: Färg på talet.

    Returns:
        HTML för en tabellcell.
    """
    sub_block = ""
    if sub:
        sub_block = (
            f'<div style="font-size:12px;color:{INK_FAINT};margin-top:3px">'
            f"{sub}</div>"
        )

    return f"""
      <td style="padding:0 10px 0 0;vertical-align:top;width:33%">
        <div style="font-size:10px;letter-spacing:.08em;
          text-transform:uppercase;color:{INK_FAINT};margin-bottom:5px">
          {_esc(label)}</div>
        <div style="font-size:18px;font-weight:700;color:{color};
          line-height:1.2">{value}</div>
        {sub_block}
      </td>
    """


def _change_parts(change: Change | None) -> tuple[str, str, str]:
    """Formatera en förändring till tal, förtydligande och färg.

    Args:
        change: Förändringen, eller None om jämförelse saknas.

    Returns:
        Tupel med tal, förtydligande och färg.
    """
    if change is None:
        return "&mdash;", "första mätningen", INK_FAINT
    return (
        _signed_money(change.absolute),
        _signed_pct(change.percent),
        _tone(change.absolute),
    )


def _kpi_panel(kpi: PortfolioKPI | None, portfolio: Portfolio) -> str:
    """Bygg nyckeltalspanelen överst i brevet.

    Args:
        kpi: Nyckeltalen, eller None om historik saknas.
        portfolio: Portföljen, används när kpi saknas.

    Returns:
        HTML för panelen.
    """
    if kpi is None:
        cells = _kpi_cell(
            "Portföljvärde", _money(portfolio.total_value)
        ) + _kpi_cell("Kassa", _money(portfolio.state.cash))
        history_row = ""
    else:
        week_value, week_pct, week_color = _change_parts(kpi.since_last_letter)

        since_label = "Sedan förra brevet"
        if kpi.since_last_letter is not None:
            since_label = f"Sedan {kpi.since_last_letter.since}"

        cells = (
            _kpi_cell(
                "Portföljvärde",
                _money(kpi.total_value),
                f"varav {_money(kpi.cash)} kassa",
            )
            + _kpi_cell(since_label, week_value, week_pct, week_color)
            + _kpi_cell(
                "Totalt",
                _signed_money(kpi.total_return.absolute),
                _signed_pct(kpi.total_return.percent),
                _tone(kpi.total_return.absolute),
            )
        )

        history_row = ""
        if kpi.since_first_letter is not None:
            first = kpi.since_first_letter
            history_row = f"""
            <tr><td style="padding:14px 18px 0">
              <div style="border-top:1px solid {RULE_SOFT};padding-top:12px;
                font-size:13px;color:{INK_SOFT};line-height:1.5">
                Sedan första brevet {_esc(first.since)}:
                <strong style="color:{_tone(first.absolute)}">
                  {_signed_money(first.absolute)}</strong>
                <span style="color:{INK_FAINT}">
                  ({_signed_pct(first.percent)}) &middot;
                  {kpi.weeks_measured} mätpunkter</span>
              </div>
            </td></tr>
            """

    return f"""
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"
      style="width:100%;background:{CANVAS};border-radius:10px;
      margin-bottom:28px">
      <tr><td style="padding:18px 18px 0">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0"
          style="width:100%">
          <tr>{cells}</tr>
        </table>
      </td></tr>
      {history_row}
      <tr><td style="height:18px;font-size:0;line-height:0">&nbsp;</td></tr>
    </table>
    """


def _movers_block(kpi: PortfolioKPI | None) -> str:
    """Bygg listan över veckans största kursrörelser.

    Args:
        kpi: Nyckeltalen.

    Returns:
        HTML, eller tom sträng om underlag saknas.
    """
    if kpi is None or not kpi.movers:
        return ""

    rows: list[str] = []
    for ticker, percent, kronor in kpi.movers[:5]:
        rows.append(
            f"""
            <tr>
              <td style="padding:6px 0">{_ticker_link(ticker, 14)}</td>
              <td style="padding:6px 0;text-align:right;font-size:14px;
                color:{_tone(percent)};font-weight:600;white-space:nowrap">
                {_signed_pct(percent)}</td>
              <td style="padding:6px 0 6px 16px;text-align:right;
                font-size:14px;color:{INK_SOFT};white-space:nowrap">
                {_signed_money(kronor)}</td>
            </tr>
            """
        )

    return f"""
    {_heading("Störst rörelse sedan förra brevet")}
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"
      style="width:100%;margin-bottom:30px">
      {"".join(rows)}
    </table>
    """


def _action_card(
    action: str,
    ticker: str,
    amount_html: str,
    reasoning: str,
    news_impact: str = "",
    profile: str = "",
) -> str:
    """Bygg ett åtgärdskort.

    Kort i stället för tabellrader, eftersom fyra kolumner blir oläsliga på
    en telefon.

    Args:
        action: buy, sell, reduce, hold eller avstå.
        ticker: Aktiens symbol.
        amount_html: Belopp eller annan storleksangivelse, som HTML.
        reasoning: Motivering från analysen.
        news_impact: Nyhetspåverkan, om analysen angav någon.
        profile: Kort beskrivning av bolagets verksamhet.

    Returns:
        HTML för ett kort.
    """
    label = ACTION_LABELS.get(action, action.title())
    color = ACTION_COLORS.get(action, INK_FAINT)

    profile_block = ""
    if profile:
        profile_block = (
            f'<div style="font-size:13px;color:{INK_SOFT};margin-top:4px;'
            f'line-height:1.45">{_esc(profile)}</div>'
        )

    news_block = ""
    if news_impact and news_impact.lower() not in {"inga relevanta nyheter", "none"}:
        news_block = (
            f'<div style="font-size:13px;color:{INK_FAINT};margin-top:9px;'
            f'line-height:1.5"><em>Nyheter:</em> {_esc(news_impact)}</div>'
        )

    return f"""
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"
      style="width:100%;background:{PAPER};border:1px solid {RULE};
      border-left:3px solid {color};border-radius:8px;margin-bottom:12px">
      <tr><td style="padding:14px 16px">
        <table role="presentation" cellpadding="0" cellspacing="0" border="0"
          style="width:100%">
          <tr>
            <td style="vertical-align:top">
              <span style="display:inline-block;padding:3px 9px;
                border-radius:11px;background:{color};color:#ffffff;
                font-size:11px;font-weight:700;letter-spacing:.04em">
                {label}</span>
              <span style="margin-left:8px">{_ticker_link(ticker)}</span>
            </td>
            <td style="text-align:right;vertical-align:top;font-size:14px;
              color:{INK};font-weight:700;white-space:nowrap;
              padding-left:10px">{amount_html}</td>
          </tr>
        </table>
        {profile_block}
        <div style="font-size:14px;color:{INK};margin-top:11px;
          line-height:1.55">{_esc(reasoning)}</div>
        {news_block}
      </td></tr>
    </table>
    """


def _build_action_cards(
    result: dict[str, Any],
    portfolio: Portfolio,
    profiles: dict[str, str] | None = None,
) -> tuple[str, int]:
    """Bygg alla åtgärdskort.

    Args:
        result: Analysresultatet.
        portfolio: Portföljen, används för att räkna om procent till kronor.
        profiles: Korta bolagsbeskrivningar per ticker.

    Returns:
        Tupel med HTML och antalet åtgärder som kräver handling.
    """
    total_value = portfolio.total_value
    profiles = profiles or {}
    cards: list[str] = []
    actionable = 0

    for item in result.get("buy_recommendations") or []:
        ticker = item.get("ticker", "")
        allocation = item.get("allocation_pct")
        amount = "&mdash;"
        subs: list[str] = []

        if isinstance(allocation, (int, float)) and not isinstance(allocation, bool):
            amount = _money(total_value * allocation / 100)
            subs.append(f"{allocation:g} % av portföljen")

        target = item.get("target_price")
        if isinstance(target, (int, float)) and not isinstance(target, bool):
            subs.append("riktkurs " + f"{target:.2f}".replace(".", ",") + " kr")

        risk = RISK_LABELS.get(str(item.get("risk_level", "")).lower())
        if risk:
            subs.append(risk)

        cards.append(
            _action_card(
                "buy",
                ticker,
                amount + "".join(_sub(s) for s in subs),
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )
        actionable += 1

    for item in result.get("sell_recommendations") or []:
        action = str(item.get("action", "sell")).lower()
        ticker = item.get("ticker", "")
        position = portfolio.state.positions.get(ticker)

        # Analysen listar ibland ett bolag du inte äger. Som säljorder skulle
        # det inbjuda till en felaktig order i Avanza, så det märks om.
        if position is None:
            cards.append(
                _action_card(
                    "avstå",
                    ticker,
                    f'<span style="font-weight:400;font-size:13px;'
                    f'color:{INK_FAINT}">du äger inte detta</span>',
                    item.get("reasoning", ""),
                    item.get("news_impact", ""),
                    profiles.get(ticker, ""),
                )
            )
            continue

        headline = "hela innehavet" if action == "sell" else "minska"
        amount = headline + _sub(
            f"{position.shares} st, {_money(position.market_value)}"
        )

        cards.append(
            _action_card(
                action,
                ticker,
                amount,
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )
        actionable += 1

    for item in result.get("avoid_candidates") or []:
        ticker = item.get("ticker", "")
        cards.append(
            _action_card(
                "avstå",
                ticker,
                f'<span style="font-weight:400;font-size:13px;'
                f'color:{INK_FAINT}">ingen åtgärd</span>',
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )

    if not cards:
        cards.append(
            f'<div style="padding:18px;background:{CANVAS};border-radius:8px;'
            f'color:{INK_SOFT};font-size:14px;margin-bottom:12px">'
            "Inga åtgärder föreslås den här veckan.</div>"
        )

    return "".join(cards), actionable


def _holdings_table(
    portfolio: Portfolio, profiles: dict[str, str] | None = None
) -> str:
    """Bygg tabellen över nuvarande innehav, störst först.

    Args:
        portfolio: Portföljen.
        profiles: Korta bolagsbeskrivningar per ticker.

    Returns:
        HTML för tabellen.
    """
    positions = portfolio.state.positions
    if not positions:
        return (
            f'<div style="padding:18px;background:{CANVAS};border-radius:8px;'
            f'color:{INK_SOFT};font-size:14px">'
            "Inga innehav registrerade. Fyll i data/holdings.yaml och kör "
            "<code>sync-holdings</code>.</div>"
        )

    profiles = profiles or {}
    total = portfolio.total_value
    rows: list[str] = []

    ordered = sorted(
        positions.items(), key=lambda item: item[1].market_value, reverse=True
    )

    for ticker, position in ordered:
        pnl = position.unrealized_pnl_pct
        weight = (position.market_value / total * 100) if total else 0
        profile = profiles.get(ticker, "")

        profile_block = ""
        if profile:
            profile_block = (
                f'<div style="font-size:12px;color:{INK_FAINT};margin-top:3px;'
                f'line-height:1.4">{_esc(profile)}</div>'
            )

        rows.append(
            f"""
            <tr>
              <td style="padding:12px 0;border-top:1px solid {RULE};
                vertical-align:top">
                <div>{_ticker_link(ticker, 14)}</div>
                {profile_block}
              </td>
              <td style="padding:12px 0 12px 12px;border-top:1px solid {RULE};
                text-align:right;vertical-align:top;white-space:nowrap">
                <div style="font-size:14px;color:{INK};font-weight:600">
                  {_money(position.market_value)}</div>
                <div style="font-size:12px;color:{INK_FAINT};margin-top:3px">
                  {position.shares} st &middot; {weight:.0f} %</div>
              </td>
              <td style="padding:12px 0 12px 12px;border-top:1px solid {RULE};
                text-align:right;vertical-align:top;white-space:nowrap">
                <div style="font-size:14px;color:{_tone(pnl)};font-weight:700">
                  {_signed_pct(pnl)}</div>
                <div style="font-size:12px;color:{INK_FAINT};margin-top:3px">
                  {_signed_money(position.unrealized_pnl)}</div>
              </td>
            </tr>
            """
        )

    return f"""
    <table role="presentation" cellpadding="0" cellspacing="0" border="0"
      style="width:100%;border-collapse:collapse">
      {"".join(rows)}
    </table>
    """


def _watch_section(quotes: list[WatchQuote] | None) -> str:
    """Bygg avsnittet med bevakade bolag.

    Args:
        quotes: Bevakade bolag med kurs, eller None.

    Returns:
        HTML, eller tom sträng om listan är tom.
    """
    if not quotes:
        return ""

    rows: list[str] = []
    for quote in quotes:
        item = quote.item
        details = [d for d in (report_text(quote), item.note) if d]
        detail_block = ""
        if details:
            detail_block = (
                f'<div style="font-size:12px;color:{INK_FAINT};margin-top:3px;'
                f'line-height:1.4">{_esc(" · ".join(details))}</div>'
            )

        if quote.price is None:
            price_block = (
                f'<div style="font-size:12px;color:{CAUTION}">Kurs saknas</div>'
            )
        else:
            changes = []
            if quote.week_change is not None:
                changes.append(f"vecka {_signed_pct(quote.week_change)}")
            if quote.month_change is not None:
                changes.append(f"månad {_signed_pct(quote.month_change)}")
            tone = _tone(quote.week_change) if quote.week_change is not None else INK
            price = f"{quote.price:.2f}".replace(".", ",") + " kr"
            price_block = (
                f'<div style="font-size:14px;color:{INK};font-weight:600">'
                f"{price}</div>"
                f'<div style="font-size:12px;color:{tone};margin-top:3px">'
                f'{_esc(", ".join(changes))}</div>'
            )

        rows.append(
            f"""
            <tr>
              <td style="padding:12px 0;border-top:1px solid {RULE};
                vertical-align:top">
                <div>{_ticker_link(item.ticker, 14)}
                  <span style="font-size:13px;color:{INK_SOFT}">
                    {_esc(item.name)}</span></div>
                {detail_block}
              </td>
              <td style="padding:12px 0 12px 12px;border-top:1px solid {RULE};
                text-align:right;vertical-align:top;white-space:nowrap">
                {price_block}
              </td>
            </tr>
            """
        )

    return f"""
      {_heading("Bevakning")}
      <table role="presentation" cellpadding="0" cellspacing="0" border="0"
        style="width:100%;border-collapse:collapse">
        {"".join(rows)}
      </table>
      <p style="font-size:12px;color:{INK_FAINT};margin:8px 0 30px;
        line-height:1.5">Du äger inte dessa. De följs inför rapport och ingår
        inte i rekommendationerna. Listan finns i data/watchlist.yaml.</p>
    """


def _prose_section(title: str, text: str) -> str:
    """Bygg en textsektion om den har innehåll.

    Args:
        title: Rubrik.
        text: Brödtext.

    Returns:
        HTML, eller tom sträng om texten saknas.
    """
    if not text:
        return ""
    return f"""
      {_heading(title)}
      <p style="font-size:14px;line-height:1.65;color:{INK};margin:0 0 30px">
        {_esc(text)}</p>
    """


def build_weekly_letter(
    result: dict[str, Any],
    portfolio: Portfolio,
    profiles: dict[str, str] | None = None,
    kpi: PortfolioKPI | None = None,
    watch: list[WatchQuote] | None = None,
) -> tuple[str, str]:
    """Bygg veckobrevets ämnesrad och HTML-kropp.

    Args:
        result: Analysresultatet från Claude.
        portfolio: Portföljen som rekommendationerna gäller.
        profiles: Korta bolagsbeskrivningar per ticker.
        kpi: Nyckeltal med jämförelse mot tidigare brev.
        watch: Bevakade bolag med kurs.

    Returns:
        Tupel med ämnesrad och HTML-kropp.
    """
    today = datetime.now()
    week = today.isocalendar().week
    profiles = profiles or {}

    action_cards, actionable = _build_action_cards(result, portfolio, profiles)

    subject = f"Aktiebrev v{week}: "
    if kpi is not None and kpi.since_last_letter is not None:
        subject += f"{_signed_pct(kpi.since_last_letter.percent)} sedan sist, "
    subject += f"{actionable} åtgärder" if actionable else "ingen åtgärd föreslås"

    holds = result.get("hold_positions") or []
    holds_text = '<div style="height:18px"></div>'
    if holds:
        holds_text = (
            f'<p style="font-size:13px;color:{INK_FAINT};margin:4px 0 30px;'
            f'line-height:1.5">Behåll utan ändring: '
            f"{_esc(', '.join(str(t) for t in holds))}.</p>"
        )

    outlook = _prose_section("Marknadsutblick", str(result.get("market_outlook", "")))
    news = _prose_section("Veckans nyheter", str(result.get("news_summary", "")))

    body = f"""
    <div style="background:{CANVAS};padding:20px 10px;font-family:{FONT};
      -webkit-text-size-adjust:100%">
      <table role="presentation" cellpadding="0" cellspacing="0" border="0"
        align="center" style="max-width:640px;width:100%;margin:0 auto;
        background:{PAPER};border-radius:14px">
        <tr><td style="padding:28px 24px 32px">

          <div style="font-size:11px;letter-spacing:.14em;
            text-transform:uppercase;color:{ACCENT};font-weight:700">
            Aktiebrev</div>
          <h1 style="font-size:25px;font-weight:700;color:{INK};
            margin:7px 0 3px;line-height:1.15">Vecka {week}</h1>
          <div style="font-size:13px;color:{INK_FAINT};margin-bottom:24px">
            {_swedish_date(today)}</div>

          {_kpi_panel(kpi, portfolio)}

          {_heading("Att göra")}
          {action_cards}
          {holds_text}

          {_movers_block(kpi)}

          {_heading("Dina innehav")}
          {_holdings_table(portfolio, profiles)}
          <div style="height:32px"></div>

          {_watch_section(watch)}

          {outlook}
          {news}

          <div style="border-top:1px solid {RULE};padding-top:18px">
            <p style="font-size:12px;line-height:1.6;color:{INK_FAINT};
              margin:0 0 10px">
              Underlaget är framtaget automatiskt med Claude och publika
              kursdata. Det är inte finansiell rådgivning, och siffrorna kan
              vara fördröjda. Kontrollera kurs och belopp i Avanza innan du
              lägger en order.
            </p>
            <p style="font-size:12px;line-height:1.6;color:{INK_FAINT};
              margin:0">
              Efter att du handlat: uppdatera
              <code style="background:{CANVAS};padding:1px 5px;
                border-radius:3px">data/holdings.yaml</code>
              så att nästa brev utgår från rätt portfölj.
            </p>
          </div>

        </td></tr>
      </table>
    </div>
    """

    return subject, body
