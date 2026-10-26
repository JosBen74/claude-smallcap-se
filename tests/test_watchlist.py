"""Tester för bevakningslistan och dess avsnitt i veckobrevet."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.data.watchlist import (
    WatchItem,
    WatchlistError,
    active_items,
    quote_items,
    read_watchlist,
    report_text,
)
from app.reporting.weekly_letter import _watch_section

TODAY = date(2026, 10, 26)


def write(tmp_path: Path, text: str) -> Path:
    """Skriv en bevakningsfil till en temporär katalog."""
    path = tmp_path / "watchlist.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_gives_empty_list(tmp_path: Path) -> None:
    assert read_watchlist(tmp_path / "saknas.yaml") == []


def test_reads_dates_and_empty_report_date(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "watch:\n"
        "  - ticker: LATO-B.ST\n    name: Latour B\n"
        "    report_date: 2026-11-03\n    until: 2026-11-08\n"
        "  - ticker: MYCR.ST\n    report_date:\n",
    )
    latour, mycronic = read_watchlist(path)
    assert latour.report_date == date(2026, 11, 3)
    assert latour.until == date(2026, 11, 8)
    assert mycronic.report_date is None
    assert mycronic.name == "MYCR.ST"


def test_bad_date_raises(tmp_path: Path) -> None:
    path = write(tmp_path, "watch:\n  - ticker: X.ST\n    until: snart\n")
    with pytest.raises(WatchlistError):
        read_watchlist(path)


def test_expired_items_are_dropped() -> None:
    items = [
        WatchItem("A.ST", "A", until=date(2026, 10, 25)),
        WatchItem("B.ST", "B", until=TODAY),
        WatchItem("C.ST", "C"),
    ]
    assert [i.ticker for i in active_items(items, TODAY)] == ["B.ST", "C.ST"]


def test_quote_changes_and_countdown() -> None:
    close = pd.Series([100.0] * 15 + [110.0] * 5 + [121.0])
    item = WatchItem("LATO-B.ST", "Latour B", report_date=date(2026, 11, 3))
    (quote,) = quote_items([item], TODAY, fetch=lambda _t: pd.DataFrame({"Close": close}))
    assert quote.price == 121.0
    assert quote.week_change == pytest.approx(10.0)
    assert quote.month_change == pytest.approx(21.0)
    assert report_text(quote) == "rapport 3/11, om 8 dagar"


def test_failed_fetch_keeps_item_without_price() -> None:
    def broken(_ticker: str) -> pd.DataFrame:
        raise ConnectionError("nere")

    (quote,) = quote_items([WatchItem("MYCR.ST", "Mycronic")], TODAY, fetch=broken)
    assert quote.price is None
    assert "Kurs saknas" in _watch_section([quote])


def test_section_is_empty_without_items() -> None:
    assert _watch_section([]) == ""
    assert _watch_section(None) == ""
