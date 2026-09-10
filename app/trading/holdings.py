"""Synk från en handskriven innehavsfil till portföljen.

Avanza har inget API, och deras villkor förbjuder automatiserad åtkomst. Den
lagliga vägen är därför att du för in innehaven själv. Filen är avsiktligt
enkel: ticker, antal och genomsnittligt anskaffningsvärde, plus kassan.

Poängen är att rekommendationerna ska utgå från det du faktiskt äger. En
simulerad portfölj ger råd som inte går att följa.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import DATA_DIR
from .portfolio import Portfolio, Position

HOLDINGS_PATH = DATA_DIR / "holdings.yaml"

TEMPLATE = """# Dina faktiska innehav hos Avanza.
#
# Uppdatera efter varje affär, eller en gång i veckan innan brevet går ut.
# Hämta siffrorna från Avanzas innehavssida eller deras CSV-export.
#
# ticker: använd Yahoo-formatet med .ST, till exempel ERIC-B.ST
# shares: antal aktier
# avg_cost: ditt genomsnittliga anskaffningsvärde per aktie i SEK

cash: 0

holdings: []
#  - ticker: ERIC-B.ST
#    shares: 100
#    avg_cost: 92.50
"""


class HoldingsError(Exception):
    """Innehavsfilen saknas, är trasig eller innehåller orimliga värden."""


def ensure_template() -> bool:
    """Skapa en tom innehavsfil om ingen finns.

    Returns:
        True om en ny fil skapades.
    """
    if HOLDINGS_PATH.exists():
        return False

    HOLDINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    HOLDINGS_PATH.write_text(TEMPLATE, encoding="utf-8")
    return True


def read_holdings(path: Path | None = None) -> tuple[list[dict[str, Any]], float]:
    """Läs och validera innehavsfilen.

    Args:
        path: Sökväg till filen. Standard är data/holdings.yaml.

    Returns:
        Tupel med listan av innehav och kassan.

    Raises:
        HoldingsError: Om filen saknas, är trasig eller innehåller värden
            som inte går att lita på.
    """
    source = path or HOLDINGS_PATH

    if not source.exists():
        raise HoldingsError(
            f"Innehavsfilen saknas: {source}. Kör 'sync-holdings' en gång "
            f"för att skapa en mall."
        )

    try:
        raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise HoldingsError(f"Innehavsfilen går inte att tolka: {exc}") from exc

    if raw is None:
        raise HoldingsError(f"Innehavsfilen {source} är tom")
    if not isinstance(raw, dict):
        raise HoldingsError("Innehavsfilen måste ha cash och holdings på toppnivå")

    cash = raw.get("cash", 0)
    if not isinstance(cash, (int, float)) or isinstance(cash, bool) or cash < 0:
        raise HoldingsError(f"cash måste vara ett tal som inte är negativt, fick {cash!r}")

    holdings = raw.get("holdings") or []
    if not isinstance(holdings, list):
        raise HoldingsError("holdings måste vara en lista")

    validated: list[dict[str, Any]] = []
    seen: set[str] = set()

    for index, entry in enumerate(holdings, start=1):
        if not isinstance(entry, dict):
            raise HoldingsError(f"Innehav {index} är inte ett objekt")

        ticker = entry.get("ticker")
        if not isinstance(ticker, str) or not ticker.strip():
            raise HoldingsError(f"Innehav {index} saknar giltig ticker")
        ticker = ticker.strip()
        if ticker in seen:
            raise HoldingsError(f"{ticker} förekommer flera gånger i innehavsfilen")
        seen.add(ticker)

        shares = entry.get("shares")
        if not isinstance(shares, int) or isinstance(shares, bool) or shares <= 0:
            raise HoldingsError(
                f"{ticker}: shares måste vara ett positivt heltal, fick {shares!r}"
            )

        avg_cost = entry.get("avg_cost")
        if (
            not isinstance(avg_cost, (int, float))
            or isinstance(avg_cost, bool)
            or avg_cost <= 0
        ):
            raise HoldingsError(
                f"{ticker}: avg_cost måste vara ett positivt tal, fick {avg_cost!r}"
            )

        validated.append(
            {"ticker": ticker, "shares": shares, "avg_cost": float(avg_cost)}
        )

    return validated, float(cash)


def sync_to_portfolio(portfolio: Portfolio, path: Path | None = None) -> dict[str, Any]:
    """Skriv innehavsfilens läge till portföljen.

    Ersätter portföljens positioner och kassa helt. Innehavsfilen är
    sanningen, eftersom det är den som speglar Avanza.

    Args:
        portfolio: Portföljen att uppdatera.
        path: Sökväg till innehavsfilen.

    Returns:
        Sammanfattning med antal innehav, kassa och vilka tickers som lagts
        till respektive tagits bort sedan förra synken.

    Raises:
        HoldingsError: Om innehavsfilen inte går att använda.
    """
    holdings, cash = read_holdings(path)

    previous = set(portfolio.state.positions)
    now = datetime.now().isoformat()

    positions: dict[str, Position] = {}
    for entry in holdings:
        ticker = entry["ticker"]
        existing = portfolio.state.positions.get(ticker)
        positions[ticker] = Position(
            ticker=ticker,
            shares=entry["shares"],
            avg_cost=entry["avg_cost"],
            current_price=existing.current_price if existing else 0.0,
            last_updated=now,
        )

    portfolio.state.positions = positions
    portfolio.state.cash = cash
    portfolio._save()

    current = set(positions)
    return {
        "count": len(positions),
        "cash": cash,
        "added": sorted(current - previous),
        "removed": sorted(previous - current),
    }
