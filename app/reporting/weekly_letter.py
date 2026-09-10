"""Veckobrev med rekommendationer att agera på manuellt.

Brevet är byggt för att läsas i telefonen på söndagskvällen och utföras i
Avanza på måndagen. Därför står det som ska göras överst, med belopp och
motivering, och resten under.

Beloppen anges i kronor och inte i antal aktier. Kursen hinner ändras till
måndagen, och du ser den ändå i Avanza när du lägger ordern.

Ingen order läggs härifrån. Det här är ett underlag, inte ett handelssystem.
"""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any

from ..trading.portfolio import Portfolio

ACTION_LABELS = {
    "buy": "Köp",
    "sell": "Sälj",
    "reduce": "Minska",
    "hold": "Behåll",
    "avstå": "Avstå",
}

ACTION_COLORS = {
    "buy": "#558434",
    "sell": "#D24B4B",
    "reduce": "#F5BD41",
    "hold": "#6b7280",
    "avstå": "#6b7280",
}

RISK_LABELS = {"low": "låg risk", "medium": "medelrisk", "high": "hög risk"}


def _esc(value: Any) -> str:
    """Escapa ett värde för HTML.

    Args:
        value: Värdet att escapa.

    Returns:
        Säker HTML-text.
    """
    return html.escape(str(value if value is not None else ""))


def _money(value: float) -> str:
    """Formatera ett belopp i kronor med tusentalsavgränsare.

    Args:
        value: Beloppet.

    Returns:
        Formaterad sträng, till exempel "12 500 kr".
    """
    return f"{value:,.0f}".replace(",", " ") + " kr"


def _action_row(
    action: str,
    ticker: str,
    amount_text: str,
    reasoning: str,
    news_impact: str = "",
    profile: str = "",
) -> str:
    """Bygg en rad i åtgärdstabellen.

    Args:
        action: buy, sell, reduce, hold eller avstå.
        ticker: Aktiens symbol.
        amount_text: Belopp eller annan storleksangivelse.
        reasoning: Motivering från analysen.
        news_impact: Nyhetspåverkan, om analysen angav någon.
        profile: Kort beskrivning av bolagets verksamhet.

    Returns:
        HTML för en tabellrad.
    """
    label = ACTION_LABELS.get(action, action.title())
    color = ACTION_COLORS.get(action, "#6b7280")

    news_block = ""
    if news_impact and news_impact.lower() not in {"inga relevanta nyheter", "none"}:
        news_block = (
            f'<div style="margin-top:6px;color:#6b7280;font-size:13px">'
            f"Nyheter: {_esc(news_impact)}</div>"
        )

    profile_block = ""
    if profile:
        profile_block = (
            f'<div style="color:#6b7280;font-size:13px;font-weight:400;'
            f'margin-top:3px;white-space:normal">{_esc(profile)}</div>'
        )

    return f"""
      <tr style="border-top:1px solid #e5e7eb">
        <td style="padding:12px 8px;vertical-align:top">
          <span style="display:inline-block;padding:3px 10px;border-radius:12px;
            background:{color};color:#ffffff;font-size:12px;font-weight:600">
            {label}</span>
        </td>
        <td style="padding:12px 8px;vertical-align:top;min-width:150px">
          <strong>{_esc(ticker)}</strong>{profile_block}
        </td>
        <td style="padding:12px 8px;vertical-align:top;white-space:nowrap">
          {_esc(amount_text)}
        </td>
        <td style="padding:12px 8px;vertical-align:top;color:#374151;font-size:14px">
          {_esc(reasoning)}{news_block}
        </td>
      </tr>
    """


def _build_action_rows(
    result: dict[str, Any],
    portfolio: Portfolio,
    profiles: dict[str, str] | None = None,
) -> tuple[str, int]:
    """Bygg alla rader för åtgärdstabellen.

    Args:
        result: Analysresultatet.
        portfolio: Portföljen, används för att räkna om procent till kronor.
        profiles: Korta bolagsbeskrivningar per ticker.

    Returns:
        Tupel med HTML och antalet åtgärder som kräver handling.
    """
    total_value = portfolio.total_value
    profiles = profiles or {}
    rows: list[str] = []
    actionable = 0

    for item in result.get("buy_recommendations") or []:
        allocation = item.get("allocation_pct")
        amount = ""
        if isinstance(allocation, (int, float)) and not isinstance(allocation, bool):
            amount = f"{_money(total_value * allocation / 100)} ({allocation:g} %)"

        target = item.get("target_price")
        if isinstance(target, (int, float)) and not isinstance(target, bool):
            amount = f"{amount} runt {target:.2f} kr" if amount else f"runt {target:.2f} kr"

        risk = RISK_LABELS.get(str(item.get("risk_level", "")).lower())
        if risk:
            amount = f"{amount}<br><span style='color:#6b7280;font-size:13px'>{risk}</span>"

        ticker = item.get("ticker", "")
        rows.append(
            _action_row(
                "buy",
                ticker,
                amount or "—",
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )
        actionable += 1

    for item in result.get("avoid_candidates") or []:
        ticker = item.get("ticker", "")
        rows.append(
            _action_row(
                "avstå",
                ticker,
                "ingen åtgärd",
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )

    for item in result.get("sell_recommendations") or []:
        action = str(item.get("action", "sell")).lower()
        ticker = item.get("ticker", "")
        position = portfolio.state.positions.get(ticker)

        # Analysen listar ibland ett bolag du inte äger, som ett avstå-råd.
        # Att visa det som en säljorder inbjuder till en felaktig order i
        # Avanza, så det märks om till "avstå" och räknas inte som åtgärd.
        if position is None:
            rows.append(
                _action_row(
                    "avstå",
                    ticker,
                    "du äger inte detta",
                    item.get("reasoning", ""),
                    item.get("news_impact", ""),
                    profiles.get(ticker, ""),
                )
            )
            continue

        if action == "sell":
            amount = f"hela innehavet, {position.shares} st"
        else:
            amount = f"del av {position.shares} st"

        rows.append(
            _action_row(
                action,
                ticker,
                amount,
                item.get("reasoning", ""),
                item.get("news_impact", ""),
                profiles.get(ticker, ""),
            )
        )
        actionable += 1

    if not rows:
        rows.append(
            '<tr><td colspan="4" style="padding:16px;color:#6b7280">'
            "Inga åtgärder föreslås den här veckan."
            "</td></tr>"
        )

    return "".join(rows), actionable


def _holdings_rows(
    portfolio: Portfolio, profiles: dict[str, str] | None = None
) -> str:
    """Bygg tabellrader för nuvarande innehav.

    Args:
        portfolio: Portföljen.
        profiles: Korta bolagsbeskrivningar per ticker.

    Returns:
        HTML för tabellkroppen.
    """
    positions = portfolio.state.positions
    if not positions:
        return (
            '<tr><td colspan="4" style="padding:16px;color:#6b7280">'
            "Inga innehav registrerade. Fyll i data/holdings.yaml och kör "
            "<code>sync-holdings</code>.</td></tr>"
        )

    profiles = profiles or {}
    rows: list[str] = []
    for ticker, position in sorted(positions.items()):
        pnl = position.unrealized_pnl_pct
        profile = profiles.get(ticker, "")
        profile_block = (
            f'<div style="color:#6b7280;font-size:12px;font-weight:400;'
            f'margin-top:2px">{_esc(profile)}</div>'
            if profile
            else ""
        )
        color = "#558434" if pnl >= 0 else "#D24B4B"
        rows.append(
            f"""
            <tr style="border-top:1px solid #e5e7eb">
              <td style="padding:10px 8px"><strong>{_esc(ticker)}</strong>
                {profile_block}</td>
              <td style="padding:10px 8px;text-align:right">{position.shares} st</td>
              <td style="padding:10px 8px;text-align:right">
                {_money(position.market_value)}</td>
              <td style="padding:10px 8px;text-align:right;color:{color};
                font-weight:600">{pnl:+.1f} %</td>
            </tr>
            """
        )
    return "".join(rows)


def _section(title: str, text: str) -> str:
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
      <h2 style="font-size:17px;margin:0 0 8px">{_esc(title)}</h2>
      <p style="line-height:1.6;color:#374151;margin:0 0 28px">{_esc(text)}</p>
    """


def build_weekly_letter(
    result: dict[str, Any],
    portfolio: Portfolio,
    profiles: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Bygg veckobrevets ämnesrad och HTML-kropp.

    Args:
        result: Analysresultatet från Claude, med nycklarna
            buy_recommendations, sell_recommendations, hold_positions,
            market_outlook och news_summary.
        portfolio: Portföljen som rekommendationerna gäller.

    Returns:
        Tupel med ämnesrad och HTML-kropp.
    """
    today = datetime.now()
    week = today.isocalendar().week

    profiles = profiles or {}
    action_rows, actionable = _build_action_rows(result, portfolio, profiles)

    if actionable:
        subject = f"Aktiebrev v{week}: {actionable} åtgärder föreslås"
    else:
        subject = f"Aktiebrev v{week}: ingen åtgärd föreslås"

    holds = result.get("hold_positions") or []
    holds_text = ""
    if holds:
        holds_text = (
            '<p style="color:#6b7280;font-size:14px;margin:0 0 28px">'
            f"Behåll utan ändring: {_esc(', '.join(str(t) for t in holds))}.</p>"
        )

    body = f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,
      Arial,sans-serif;max-width:680px;margin:0 auto;padding:16px;color:#111827">

      <h1 style="font-size:22px;margin:0 0 4px">Aktiebrev vecka {week}</h1>
      <p style="color:#6b7280;margin:0 0 24px;font-size:14px">
        {today.strftime('%Y-%m-%d')} &middot; Portföljvärde
        {_money(portfolio.total_value)} &middot; Kassa
        {_money(portfolio.state.cash)}
      </p>

      <h2 style="font-size:17px;margin:0 0 8px">Att göra</h2>
      <table style="width:100%;border-collapse:collapse;margin-bottom:20px">
        <tbody>{action_rows}</tbody>
      </table>
      {holds_text}

      <h2 style="font-size:17px;margin:0 0 8px">Dina innehav</h2>
      <table style="width:100%;border-collapse:collapse;margin-bottom:28px;
        font-size:14px">
        <tbody>{_holdings_rows(portfolio, profiles)}</tbody>
      </table>

      {_section("Marknadsutblick", str(result.get("market_outlook", "")))}
      {_section("Veckans nyheter", str(result.get("news_summary", "")))}

      <div style="border-top:1px solid #e5e7eb;padding-top:16px;margin-top:8px">
        <p style="color:#6b7280;font-size:13px;line-height:1.6;margin:0">
          Underlaget är framtaget automatiskt med Claude och publika kursdata.
          Det är inte finansiell rådgivning, och siffrorna kan vara fördröjda.
          Kontrollera kurs och belopp i Avanza innan du lägger en order.
        </p>
        <p style="color:#6b7280;font-size:13px;line-height:1.6;margin:12px 0 0">
          Efter att du handlat: uppdatera <code>data/holdings.yaml</code> så att
          nästa veckas brev utgår från rätt portfölj.
        </p>
      </div>
    </div>
    """

    return subject, body
