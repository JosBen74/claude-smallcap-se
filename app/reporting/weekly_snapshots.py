"""Historik över portföljen, mätt en gång per veckobrev.

Utan en mätpunkt per brev går det inte att säga vad som hänt sedan förra
gången. Snapshotet tas när brevet byggs, så serien följer breven och inte
kalendern: hoppar en vecka över blir jämförelsen mot det brev du faktiskt
fick, inte mot en vecka som aldrig mättes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import DATA_DIR
from ..trading.portfolio import Portfolio

SNAPSHOT_PATH = DATA_DIR / "weekly_snapshots.json"


@dataclass(frozen=True)
class Change:
    """En förändring uttryckt i både kronor och procent.

    Args:
        absolute: Förändring i kronor.
        percent: Förändring i procent.
        since: Datum förändringen mäts från, som ISO-sträng.
    """

    absolute: float
    percent: float
    since: str


@dataclass(frozen=True)
class PortfolioKPI:
    """Nyckeltal för veckobrevet.

    Args:
        total_value: Portföljvärde nu.
        cash: Likvida medel.
        invested_capital: Anskaffningsvärde plus kassa.
        total_return: Avkastning mot satsat kapital.
        since_last_letter: Förändring sedan förra brevet, None första gången.
        since_first_letter: Förändring sedan första mätpunkten.
        weeks_measured: Antal mätpunkter i serien, inklusive dagens.
        movers: Innehavens förändring sedan förra brevet, störst först.
    """

    total_value: float
    cash: float
    invested_capital: float
    total_return: Change
    since_last_letter: Change | None
    since_first_letter: Change | None
    weeks_measured: int
    movers: list[tuple[str, float, float]]


def _load() -> list[dict[str, Any]]:
    """Läs snapshotserien från disk.

    Returns:
        Lista med mätpunkter, äldst först. Tom vid trasig eller saknad fil.
    """
    if not SNAPSHOT_PATH.exists():
        return []

    try:
        text = SNAPSHOT_PATH.read_text(encoding="utf-8").strip()
        if not text:
            return []
        data = json.loads(text)
    except (OSError, json.JSONDecodeError):
        return []

    if not isinstance(data, dict):
        return []

    snapshots = data.get("snapshots")
    return snapshots if isinstance(snapshots, list) else []


def _save(snapshots: list[dict[str, Any]]) -> None:
    """Skriv snapshotserien till disk.

    Args:
        snapshots: Mätpunkterna att spara.
    """
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        SNAPSHOT_PATH.write_text(
            json.dumps({"snapshots": snapshots}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def _change(now: float, before: float, since: str) -> Change:
    """Räkna ut en förändring i kronor och procent.

    Args:
        now: Värdet nu.
        before: Värdet att jämföra mot.
        since: Datum jämförelsen utgår från.

    Returns:
        Förändringen.
    """
    absolute = now - before
    percent = (absolute / before * 100) if before else 0.0
    return Change(absolute=absolute, percent=percent, since=since)


def _movers(
    portfolio: Portfolio, previous: dict[str, Any] | None
) -> list[tuple[str, float, float]]:
    """Räkna ut hur varje innehav rört sig sedan förra brevet.

    Jämförelsen görs på kurs och inte på värde, så att ett köp eller en
    försäljning under veckan inte räknas som kursrörelse.

    Args:
        portfolio: Portföljen nu.
        previous: Föregående mätpunkt.

    Returns:
        Lista med (ticker, procent, kronor), störst rörelse först.
    """
    if not previous:
        return []

    old_prices = previous.get("prices") or {}
    movers: list[tuple[str, float, float]] = []

    for ticker, position in portfolio.state.positions.items():
        before = old_prices.get(ticker)
        if not isinstance(before, (int, float)) or before <= 0:
            continue
        if position.current_price <= 0:
            continue

        percent = (position.current_price - before) / before * 100
        kronor = (position.current_price - before) * position.shares
        movers.append((ticker, percent, kronor))

    movers.sort(key=lambda item: abs(item[1]), reverse=True)
    return movers


def record_and_compare(portfolio: Portfolio) -> PortfolioKPI:
    """Spara dagens mätpunkt och jämför mot tidigare brev.

    Args:
        portfolio: Portföljen att mäta.

    Returns:
        Nyckeltalen för brevet.
    """
    snapshots = _load()
    today = datetime.now().strftime("%Y-%m-%d")

    # En omkörning samma dag ersätter dagens mätpunkt i stället för att
    # lägga till en till, annars blir "sedan förra brevet" alltid noll.
    previous = None
    for snapshot in reversed(snapshots):
        if snapshot.get("date") != today:
            previous = snapshot
            break

    total_value = portfolio.total_value
    invested = portfolio.invested_capital

    entry = {
        "date": today,
        "total_value": total_value,
        "cash": portfolio.state.cash,
        "positions_value": portfolio.positions_value,
        "invested_capital": invested,
        "prices": {
            ticker: position.current_price
            for ticker, position in portfolio.state.positions.items()
        },
    }

    snapshots = [s for s in snapshots if s.get("date") != today]
    snapshots.append(entry)
    snapshots.sort(key=lambda s: str(s.get("date", "")))
    _save(snapshots)

    since_last = None
    if previous:
        since_last = _change(
            total_value,
            float(previous.get("total_value", 0) or 0),
            str(previous.get("date", "")),
        )

    since_first = None
    first = snapshots[0] if snapshots else None
    if first and first is not entry and first.get("date") != today:
        since_first = _change(
            total_value,
            float(first.get("total_value", 0) or 0),
            str(first.get("date", "")),
        )

    return PortfolioKPI(
        total_value=total_value,
        cash=portfolio.state.cash,
        invested_capital=invested,
        total_return=_change(total_value, invested, "anskaffning"),
        since_last_letter=since_last,
        since_first_letter=since_first,
        weeks_measured=len(snapshots),
        movers=_movers(portfolio, previous),
    )
