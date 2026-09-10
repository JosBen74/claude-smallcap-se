"""Tester för veckobrevets nyckeltal.

Jämförelsen mot förra brevet är hela poängen med modulen, så den prövas med
en riktig serie mätpunkter och inte bara med den första.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.reporting import weekly_snapshots
from app.trading.portfolio import Portfolio, Position


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Lägg snapshotfilen i en temporär katalog."""
    path = tmp_path / "weekly_snapshots.json"
    monkeypatch.setattr(weekly_snapshots, "SNAPSHOT_PATH", path)
    return path


def make_portfolio(tmp_path: Path, shares: int, price: float, cost: float) -> Portfolio:
    """Bygg en portfölj med ett innehav och tom kassa.

    Args:
        tmp_path: Katalog för portföljfilen.
        shares: Antal aktier.
        price: Aktuell kurs.
        cost: Anskaffningsvärde per aktie.

    Returns:
        En portfölj.
    """
    portfolio = Portfolio(data_path=tmp_path / "portfolio.json")
    portfolio.state.cash = 0.0
    portfolio.state.positions = {
        "TEST.ST": Position(
            ticker="TEST.ST",
            shares=shares,
            avg_cost=cost,
            current_price=price,
        )
    }
    return portfolio


def test_first_letter_has_no_comparison(isolated: Path, tmp_path: Path) -> None:
    """Första brevet kan inte jämföra med något."""
    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)

    kpi = weekly_snapshots.record_and_compare(portfolio)

    assert kpi.since_last_letter is None
    assert kpi.since_first_letter is None
    assert kpi.weeks_measured == 1
    assert kpi.movers == []


def test_total_return_uses_invested_capital(isolated: Path, tmp_path: Path) -> None:
    """Avkastningen mäts mot anskaffningsvärde plus kassa."""
    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)

    kpi = weekly_snapshots.record_and_compare(portfolio)

    assert kpi.total_value == pytest.approx(1000.0)
    assert kpi.invested_capital == pytest.approx(800.0)
    assert kpi.total_return.absolute == pytest.approx(200.0)
    assert kpi.total_return.percent == pytest.approx(25.0)


def test_second_letter_compares_with_first(isolated: Path, tmp_path: Path) -> None:
    """Andra brevet ska visa förändringen sedan det första."""
    # Skriv en mätpunkt daterad tidigare, som om förra veckans brev gått ut.
    isolated.write_text(
        json.dumps(
            {
                "snapshots": [
                    {
                        "date": "2026-09-03",
                        "total_value": 800.0,
                        "cash": 0.0,
                        "positions_value": 800.0,
                        "invested_capital": 800.0,
                        "prices": {"TEST.ST": 8.0},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)
    kpi = weekly_snapshots.record_and_compare(portfolio)

    assert kpi.since_last_letter is not None
    assert kpi.since_last_letter.since == "2026-09-03"
    assert kpi.since_last_letter.absolute == pytest.approx(200.0)
    assert kpi.since_last_letter.percent == pytest.approx(25.0)
    assert kpi.weeks_measured == 2


def test_movers_use_price_not_value(isolated: Path, tmp_path: Path) -> None:
    """Rörelsen mäts på kurs, så att ett köp inte räknas som kursuppgång."""
    isolated.write_text(
        json.dumps(
            {
                "snapshots": [
                    {
                        "date": "2026-09-03",
                        "total_value": 400.0,
                        "cash": 0.0,
                        "positions_value": 400.0,
                        "invested_capital": 400.0,
                        "prices": {"TEST.ST": 8.0},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    # Antalet har fördubblats sedan förra brevet, kursen upp 25 procent.
    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)
    kpi = weekly_snapshots.record_and_compare(portfolio)

    assert len(kpi.movers) == 1
    ticker, percent, kronor = kpi.movers[0]
    assert ticker == "TEST.ST"
    assert percent == pytest.approx(25.0)
    assert kronor == pytest.approx(200.0)


def test_rerun_same_day_replaces_snapshot(isolated: Path, tmp_path: Path) -> None:
    """En omkörning samma dag får inte göra jämförelsen till noll."""
    isolated.write_text(
        json.dumps(
            {
                "snapshots": [
                    {
                        "date": "2026-09-03",
                        "total_value": 800.0,
                        "cash": 0.0,
                        "positions_value": 800.0,
                        "invested_capital": 800.0,
                        "prices": {"TEST.ST": 8.0},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)
    first = weekly_snapshots.record_and_compare(portfolio)
    second = weekly_snapshots.record_and_compare(portfolio)

    assert second.since_last_letter is not None
    assert second.since_last_letter.since == first.since_last_letter.since
    assert second.since_last_letter.absolute == pytest.approx(200.0)
    assert second.weeks_measured == 2

    stored = json.loads(isolated.read_text(encoding="utf-8"))
    assert len(stored["snapshots"]) == 2


def test_corrupt_file_starts_over(isolated: Path, tmp_path: Path) -> None:
    """En trasig snapshotfil får inte krascha brevet."""
    isolated.write_text("{trasig", encoding="utf-8")

    portfolio = make_portfolio(tmp_path, shares=100, price=10.0, cost=8.0)
    kpi = weekly_snapshots.record_and_compare(portfolio)

    assert kpi.since_last_letter is None
    assert kpi.weeks_measured == 1
