"""Tester som håller å, ä och ö vid liv genom hela brevet.

Tecknen kan gå sönder oberoende av varandra på fyra ställen: ämnesraden,
HTML-delen, textdelen och i brevets egna etiketter. Alla fyra prövas här,
eftersom felet är osynligt tills brevet ligger i inkorgen.
"""

from __future__ import annotations

from email import message_from_string
from email.header import decode_header, make_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from app.reporting.weekly_letter import build_weekly_letter
from app.trading.portfolio import Portfolio, Position

SWEDISH = "Köp SSAB. Gruvbolag på Stockholmsbörsen. Åtgärd krävs för äldre."


def build_message(subject: str, text: str, html: str) -> str:
    """Bygg ett mejl på samma sätt som notifications.send_email_report.

    Args:
        subject: Ämnesrad.
        text: Textdel.
        html: HTML-del.

    Returns:
        Meddelandet som rå sträng.
    """
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = "avsandare@example.com"
    msg["To"] = "mottagare@example.com"
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg.as_string()


def test_subject_survives_encoding() -> None:
    """Ämnesraden ska gå att avkoda tillbaka till samma text."""
    subject = "Aktiebrev v37: +2,3 % sedan sist, 6 åtgärder"

    raw = build_message(subject, SWEDISH, f"<p>{SWEDISH}</p>")
    parsed = message_from_string(raw)
    decoded = str(make_header(decode_header(parsed["Subject"])))

    assert decoded == subject


def test_body_parts_survive_encoding() -> None:
    """Både text- och HTML-delen ska komma tillbaka oförändrade som utf-8."""
    html = f"<p>{SWEDISH}</p>"

    raw = build_message("Ämne", SWEDISH, html)
    parsed = message_from_string(raw)

    found: dict[str, tuple[str | None, str]] = {}
    for part in parsed.walk():
        if part.get_content_type() in ("text/plain", "text/html"):
            charset = part.get_content_charset()
            payload = part.get_payload(decode=True)
            found[part.get_content_type()] = (
                charset,
                payload.decode(charset or "utf-8"),
            )

    assert found["text/plain"] == ("utf-8", SWEDISH)
    assert found["text/html"] == ("utf-8", html)


def test_letter_labels_are_swedish(tmp_path: Path) -> None:
    """Brevets egna etiketter ska innehålla svenska tecken, inte ASCII-ersättningar."""
    portfolio = Portfolio(data_path=tmp_path / "portfolio.json")
    portfolio.state.cash = 1000.0
    portfolio.state.positions = {
        "SSAB-B.ST": Position(
            ticker="SSAB-B.ST",
            shares=10,
            avg_cost=70.0,
            current_price=100.0,
        )
    }

    result = {
        "buy_recommendations": [
            {
                "ticker": "SSAB-B.ST",
                "action": "buy",
                "allocation_pct": 5,
                "reasoning": "Stålbolag med låg värdering.",
                "risk_level": "medium",
            }
        ],
        "hold_positions": ["SSAB-B.ST"],
        "market_outlook": "Räntan påverkar småbolagen.",
    }

    subject, body = build_weekly_letter(result, portfolio)

    # Etiketter och rubriker som ska bära svenska tecken.
    for expected in ("Köp", "Att göra", "Portföljvärde", "Dina innehav"):
        assert expected in body, f"saknar {expected!r}"

    # Vanliga ASCII-ersättningar som aldrig får dyka upp.
    for forbidden in ("Kop ", "Atgard", "Portfoljvarde", "Sälj/Salj".split("/")[1]):
        assert forbidden not in body, f"hittade ASCII-ersättning {forbidden!r}"

    assert "åtgärd" in subject.lower() or "ingen åtgärd" in subject.lower()


def test_numbers_use_swedish_decimal_comma(tmp_path: Path) -> None:
    """Procenttal ska skrivas med decimalkomma, inte punkt."""
    portfolio = Portfolio(data_path=tmp_path / "portfolio.json")
    portfolio.state.cash = 0.0
    portfolio.state.positions = {
        "TEST.ST": Position(
            ticker="TEST.ST",
            shares=100,
            avg_cost=80.0,
            current_price=100.0,
        )
    }

    _, body = build_weekly_letter({}, portfolio)

    # 25,0 % avkastning ska stå med komma.
    assert "25,0 %" in body
    assert "25.0 %" not in body
