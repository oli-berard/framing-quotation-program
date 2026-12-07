"""Build Fairburn Framing's customer quotation PDFs."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent
COUNTER_PATH = ROOT / "data" / "quote-sequence.db"
LEGACY_COUNTER_PATH = ROOT / "data" / "quote_counter.json"
START_NUMBER = 1000
SOUTH_AFRICA = timezone(timedelta(hours=2))


@contextmanager
def quote_database():
    COUNTER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(COUNTER_PATH)) as conn, conn:
        conn.row_factory = sqlite3.Row
        yield conn


def next_quote_number(conn) -> str:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS quote_sequence (id INTEGER PRIMARY KEY, last INTEGER NOT NULL)"
    )
    row = conn.execute("SELECT last FROM quote_sequence WHERE id = 1").fetchone()
    last = row["last"] if row else START_NUMBER - 1
    if row is None and LEGACY_COUNTER_PATH.exists():
        previous = json.loads(LEGACY_COUNTER_PATH.read_text(encoding="utf-8"))
        last = max(last, int(previous["last"]))
    number = last + 1
    conn.execute(
        "INSERT INTO quote_sequence (id, last) VALUES (1, ?) "
        "ON CONFLICT(id) DO UPDATE SET last = excluded.last",
        (number,),
    )
    return f"QT-{number:06d}"


def issue_quote_pdf(quote: dict, bill_to: str) -> tuple[str, bytes]:
    with quote_database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        number = next_quote_number(conn)
        pdf = build_quote_pdf(quote, bill_to, number)
    return number, pdf


def item_description(quote: dict) -> str:
    frame = quote["frame"]
    moulding = next(line for line in quote["lines"] if line["type"] == "frame")
    description = f"{frame['width_mm']:g} × {frame['height_mm']:g} mm - {moulding['description']}"
    if frame.get("box_frame"):
        description += " (Box frame)"
    extras = {"mount_board": "mount board"}
    included = [
        line["description"] if line["type"] == "glass" else extras[line["type"]]
        for line in quote["lines"]
        if line["type"] in extras or line["type"] == "glass"
    ]
    if included:
        description += " with " + ", ".join(included)
    if any(line["type"] == "accessories" for line in quote["lines"]):
        description += " - ready to hang"
    return description


def build_quote_pdf(quote: dict, bill_to: str, quote_number: str, quote_date: str | None = None) -> bytes:
    buffer = BytesIO()
    margin = 16 * mm
    content_width = A4[0] - 2 * margin - 12
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=margin, rightMargin=margin,
        topMargin=18 * mm, bottomMargin=16 * mm,
        title=f"Quote {quote_number}", author="Fairburn Framing",
    )
    body = ParagraphStyle("Body", fontName="Helvetica", fontSize=10, leading=14)
    right = ParagraphStyle("Right", parent=body, alignment=TA_RIGHT)
    dark = colors.HexColor("#373a37")
    hairline = colors.HexColor("#b8b8b8")
    quote_date = quote_date or datetime.now(SOUTH_AFRICA).strftime("%d %b %Y")

    logo = Image(str(ROOT / "static" / "fairburn-logo.png"), 58 * mm, 58 * mm)
    logo.hAlign = "LEFT"
    header = Table(
        [[logo, Paragraph(
            f'<font size="26">QUOTE</font><br/><br/><b># {quote_number}</b><br/>'
            f'{quote_date}', right,
        )]],
        colWidths=[content_width * 0.6, content_width * 0.4],
        style=TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (1, 0), (1, 0), 12),
        ]),
    )
    amount = f"R{quote['totals']['quote']:,.2f}"
    total = Table(
        [[Paragraph(f"<b>Total&nbsp;&nbsp;&nbsp;&nbsp; {amount}</b>", right)]],
        colWidths=[content_width / 2], hAlign="RIGHT",
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2f2f2")),
            ("TOPPADDING", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ]),
    )
    items = quote.get("items", [quote])
    headings = [Paragraph('<font color="white">Item &amp; Description</font>', body)]
    rows = [[Paragraph(escape(item_description(item)), body)] for item in items]
    widths = [content_width]
    if len(items) > 1:
        headings.append(Paragraph('<font color="white">Amount</font>', right))
        widths = [content_width * 0.77, content_width * 0.23]
        for number, (row, item) in enumerate(zip(rows, items), 1):
            row[0] = Paragraph(f"{number}. {escape(item_description(item))}", body)
            row.append(Paragraph(f"R{item['totals']['quote']:,.2f}", right))
    description = Table(
        [headings, *rows],
        colWidths=widths,
        repeatRows=1,
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), dark),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 1), (-1, -1), 0.5, hairline),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]),
    )
    story = [
        header, Spacer(1, 4 * mm),
        Paragraph("<b>Fairburn Framing</b><br/>Cape Town Western Cape 7700<br/>"
                  "South Africa<br/>0825574162<br/>fairburnframing@gmail.com", body),
        Spacer(1, 8 * mm), Paragraph("<b>Bill To</b>", body),
    ]
    bill_lines = bill_to.strip().splitlines()
    for line in bill_lines or ["—"]:
        story.append(Paragraph(escape(line) or "&nbsp;", body))
    story.extend([
        Spacer(1, 5 * mm), Paragraph("<b>Subject</b><br/>Picture Framing", body),
        Spacer(1, 5 * mm), description, Spacer(1, 3 * mm), total,
        Spacer(1, 9 * mm), Paragraph("<b>Notes</b><br/>Valid for 30 days", body),
    ])
    document.build(story)
    return buffer.getvalue()
