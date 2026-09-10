"""Korta bolagsbeskrivningar till veckobrevet.

En ticker säger ingenting om vad bolaget gör. Beskrivningen hämtas från
faktisk bolagsdata hos Yahoo och sammanfattas på svenska av Claude, aldrig
ur minnet: underlaget är bolagets egen verksamhetsbeskrivning, bransch och
sektor.

Resultatet cachas på disk. Ett bolags verksamhet ändras sällan, och utan
cache skulle brevet betala för samma sammanfattning varje vecka.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..config import DATA_DIR

CACHE_PATH = DATA_DIR / "company_profiles.json"
CACHE_DAYS = 180

SUMMARY_PROMPT = """Sammanfatta bolaget nedan på svenska i EXAKT en mening,
högst 20 ord. Säg vad bolaget gör: bransch, huvudprodukt eller tjänst, och
marknad om det framgår.

Använd bara uppgifterna nedan. Lägg inte till något du inte ser där.

Skriv aldrig ut att en uppgift saknas eller är okänd. Utelämna den i stället
och skriv en kortare mening om det som faktiskt står. Meningen ska läsas som
en beskrivning av bolaget, inte som en rapport om underlaget.

Ingen värdering, ingen kursutveckling, inga omdömen.

Bolag: {name}
Sektor: {sector}
Bransch: {industry}
Land: {country}
Verksamhetsbeskrivning: {summary}

Svara med enbart meningen, utan inledning och utan citattecken."""


class ProfileCache:
    """Diskcache för bolagsbeskrivningar."""

    def __init__(self, path: Path | None = None):
        """Initiera cachen.

        Args:
            path: Sökväg till cachefilen.
        """
        self.path = path or CACHE_PATH
        self.entries: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        """Läs cachen från disk. En trasig cache börjar om tyst."""
        if not self.path.exists():
            return
        try:
            text = self.path.read_text(encoding="utf-8").strip()
            if text:
                data = json.loads(text)
                if isinstance(data, dict):
                    self.entries = data
        except (OSError, json.JSONDecodeError):
            self.entries = {}

    def _save(self) -> None:
        """Skriv cachen till disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.path.write_text(
                json.dumps(self.entries, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def get(self, ticker: str) -> str | None:
        """Hämta en giltig beskrivning ur cachen.

        Args:
            ticker: Aktiens symbol.

        Returns:
            Beskrivningen, eller None om den saknas eller är för gammal.
        """
        entry = self.entries.get(ticker)
        if not entry:
            return None

        try:
            fetched = datetime.fromisoformat(str(entry.get("fetched_at", "")))
        except ValueError:
            return None

        if datetime.now() - fetched > timedelta(days=CACHE_DAYS):
            return None

        description = entry.get("description")
        return str(description) if description else None

    def put(self, ticker: str, description: str) -> None:
        """Spara en beskrivning i cachen.

        Args:
            ticker: Aktiens symbol.
            description: Beskrivningen att spara.
        """
        self.entries[ticker] = {
            "description": description,
            "fetched_at": datetime.now().isoformat(),
        }
        self._save()


def _raw_facts(ticker: str) -> dict[str, str] | None:
    """Hämta bolagsfakta från Yahoo.

    Args:
        ticker: Aktiens symbol med suffix, till exempel "ERIC-B.ST".

    Returns:
        Fakta om bolaget, eller None om uppslagningen misslyckades.
    """
    import yfinance as yf

    from .yfinance_se import _normalize_ticker

    # Rådata direkt från Yahoo. get_stock_info returnerar en fast delmängd
    # för nyckeltal och saknar både longBusinessSummary och country, vilket
    # gjorde de första beskrivningarna innehållslösa.
    try:
        info = yf.Ticker(_normalize_ticker(ticker)).info
    except Exception:  # noqa: BLE001
        return None

    if not info:
        return None

    name = info.get("longName") or info.get("shortName") or ""
    if not name:
        return None

    return {
        "name": str(name),
        "sector": str(info.get("sector") or ""),
        "industry": str(info.get("industry") or ""),
        "country": str(info.get("country") or ""),
        "summary": str(info.get("longBusinessSummary") or "")[:2000],
    }


def describe(ticker: str, analyst: Any | None = None) -> str:
    """Ge en kort svensk beskrivning av bolaget bakom en ticker.

    Args:
        ticker: Aktiens symbol.
        analyst: En Analyst att sammanfatta med. Utan den returneras
            sektor och bransch rakt av i stället.

    Returns:
        En mening om bolaget, eller tom sträng om inget kunde hämtas.
    """
    cache = ProfileCache()

    cached = cache.get(ticker)
    if cached is not None:
        return cached

    facts = _raw_facts(ticker)
    if facts is None:
        return ""

    # Utan Claude blir det bransch och sektor rakt av. Torrt men sant.
    if analyst is None:
        fallback = f"{facts['sector']}, {facts['industry']}"
        if fallback != "okänd, okänd":
            cache.put(ticker, fallback)
            return fallback
        return ""

    prompt = SUMMARY_PROMPT.format(**facts)

    try:
        description = analyst._call_claude(prompt, max_tokens=2000).strip()
    except Exception:  # noqa: BLE001
        return f"{facts['sector']}, {facts['industry']}"

    description = description.strip('"').strip()
    if not description:
        return ""

    cache.put(ticker, description)
    return description


def describe_many(tickers: list[str], analyst: Any | None = None) -> dict[str, str]:
    """Beskriv flera bolag.

    Args:
        tickers: Symbolerna att beskriva.
        analyst: En Analyst att sammanfatta med.

    Returns:
        Avbildning från ticker till beskrivning. Bolag som inte gick att
        beskriva utelämnas.
    """
    profiles: dict[str, str] = {}
    for ticker in dict.fromkeys(tickers):
        description = describe(ticker, analyst)
        if description:
            profiles[ticker] = description
    return profiles
