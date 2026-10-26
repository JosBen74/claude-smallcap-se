"""Bevakningslista för bolag du inte äger men vill följa.

Bolagen på listan visas i ett eget avsnitt i veckobrevet med kurs,
kursförändring och nästa rapportdatum. De går inte till Claude och blir
aldrig köp- eller säljråd. Poängen är att du ska se läget inför en rapport,
inte att systemet ska agera på det.

Varje post har ett slutdatum. Efter det försvinner bolaget ur brevet utan att
du behöver komma ihåg att ta bort det.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from ..config import DATA_DIR

WATCHLIST_PATH = DATA_DIR / "watchlist.yaml"


class WatchlistError(Exception):
    """Bevakningsfilen är trasig eller innehåller orimliga värden."""


@dataclass
class WatchItem:
    """Ett bevakat bolag."""

    ticker: str
    name: str
    note: str = ""
    report_date: date | None = None
    until: date | None = None


@dataclass
class WatchQuote:
    """Ett bevakat bolag med aktuell kurs."""

    item: WatchItem
    price: float | None = None
    week_change: float | None = None
    month_change: float | None = None
    days_to_report: int | None = None


def _parse_date(value: Any, field: str, ticker: str) -> date | None:
    """Tolka ett datumfält från YAML.

    Args:
        value: Värdet, som date eller sträng "ÅÅÅÅ-MM-DD".
        field: Fältnamnet, för felmeddelandet.
        ticker: Tickern, för felmeddelandet.

    Returns:
        Datumet, eller None om fältet saknas.

    Raises:
        WatchlistError: Om värdet inte är ett giltigt datum.
    """
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise WatchlistError(f"{ticker}: {field} är inget datum: {value!r}") from exc


def read_watchlist(path: Path | None = None) -> list[WatchItem]:
    """Läs bevakningslistan.

    Args:
        path: Filen att läsa. Standard är data/watchlist.yaml.

    Returns:
        Alla poster, även utgångna. En saknad fil ger tom lista.

    Raises:
        WatchlistError: Om filen inte går att tolka.
    """
    path = path or WATCHLIST_PATH
    if not path.exists():
        return []

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise WatchlistError(f"{path.name} går inte att tolka: {exc}") from exc

    items: list[WatchItem] = []
    for raw in data.get("watch") or []:
        ticker = str(raw.get("ticker") or "").strip()
        if not ticker:
            raise WatchlistError(f"En post i {path.name} saknar ticker")
        items.append(
            WatchItem(
                ticker=ticker,
                name=str(raw.get("name") or ticker),
                note=str(raw.get("note") or "").strip(),
                report_date=_parse_date(raw.get("report_date"), "report_date", ticker),
                until=_parse_date(raw.get("until"), "until", ticker),
            )
        )
    return items


def active_items(items: list[WatchItem], today: date) -> list[WatchItem]:
    """Behåll poster vars slutdatum inte passerat.

    Args:
        items: Alla poster.
        today: Dagens datum.

    Returns:
        Poster utan slutdatum eller med slutdatum i dag eller senare.
    """
    return [item for item in items if item.until is None or item.until >= today]


def _pct(history: pd.Series, days: int) -> float | None:
    """Kursförändring i procent över ett antal handelsdagar.

    Args:
        history: Stängningskurser, äldst först.
        days: Antal handelsdagar bakåt.

    Returns:
        Förändringen, eller None om historiken är för kort.
    """
    if len(history) <= days:
        return None
    base = history.iloc[-1 - days]
    if not base:
        return None
    return (history.iloc[-1] / base - 1) * 100


def quote_items(
    items: list[WatchItem],
    today: date,
    fetch: Callable[[str], pd.DataFrame] | None = None,
) -> list[WatchQuote]:
    """Hämta kurs och kursförändring för bevakade bolag.

    Ett bolag vars kurs inte går att hämta visas ändå, utan siffror, så att
    det syns att hämtningen misslyckades.

    Args:
        items: Poster att hämta kurs för.
        today: Dagens datum, för nedräkningen till rapporten.
        fetch: Funktion som ger kurshistorik för en ticker. Standard är
            yfinance med en månads historik.

    Returns:
        En post per bolag, i samma ordning.
    """
    if fetch is None:
        from .yfinance_se import get_swedish_stock

        def fetch(ticker: str) -> pd.DataFrame:
            return get_swedish_stock(ticker, period="1mo")

    quotes: list[WatchQuote] = []
    for item in items:
        days_to_report = None
        if item.report_date is not None:
            days_to_report = (item.report_date - today).days

        quote = WatchQuote(item=item, days_to_report=days_to_report)
        try:
            close = fetch(item.ticker)["Close"].dropna()
            if len(close):
                quote.price = float(close.iloc[-1])
                quote.week_change = _pct(close, 5)
                quote.month_change = _pct(close, 20)
        except Exception:  # noqa: BLE001
            pass
        quotes.append(quote)
    return quotes


def report_text(quote: WatchQuote) -> str:
    """Beskriv när nästa rapport kommer.

    Args:
        quote: Det bevakade bolaget.

    Returns:
        Text som "rapport 3 nov, om 2 dagar", eller tom sträng.
    """
    report = quote.item.report_date
    days = quote.days_to_report
    if report is None or days is None:
        return ""
    when = f"{report.day}/{report.month}"
    if days > 1:
        return f"rapport {when}, om {days} dagar"
    if days == 1:
        return f"rapport {when}, i morgon"
    if days == 0:
        return f"rapport {when}, i dag"
    return f"rapport {when}, kom för {-days} dagar sedan"
