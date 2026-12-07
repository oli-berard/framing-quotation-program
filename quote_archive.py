"""Store editable quotes and their priced snapshots."""

from datetime import datetime
import json

from quote_pdf import SOUTH_AFRICA, next_quote_number, quote_database


def ensure_archive(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS saved_quotes (
            number TEXT PRIMARY KEY,
            bill_to TEXT NOT NULL,
            editable TEXT NOT NULL,
            priced TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL
        )
    """)


def find_quotes(query: str) -> list[dict]:
    query = query.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    pattern = f"%{query}%"
    with quote_database() as conn:
        ensure_archive(conn)
        rows = conn.execute(r"""
            SELECT number, bill_to, updated_at FROM saved_quotes
            WHERE bill_to LIKE ? ESCAPE '!' OR number LIKE ? ESCAPE '!'
            ORDER BY updated_at DESC, number DESC LIMIT 10
        """, (pattern, pattern)).fetchall()
    return [{
        "number": row["number"],
        "customer": next((line.strip() for line in row["bill_to"].splitlines() if line.strip()), ""),
        "updated_at": row["updated_at"],
    } for row in rows]


def read_quote(number: str):
    with quote_database() as conn:
        ensure_archive(conn)
        row = conn.execute("SELECT * FROM saved_quotes WHERE number = ?", (number,)).fetchone()
    return row


def save_quote(payload: dict, result: dict, number: str | None, version: int | None):
    bill_to = payload.get("bill_to", "")
    editable = {"frames": payload["frames"], "bill_to": bill_to}
    updated_at = datetime.now(SOUTH_AFRICA).isoformat()
    with quote_database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_archive(conn)
        if number is None:
            number = next_quote_number(conn)
            version = 1
            conn.execute(
                "INSERT INTO saved_quotes VALUES (?, ?, ?, ?, ?, ?)",
                (number, bill_to, json.dumps(editable), json.dumps(result), updated_at, version),
            )
        else:
            cursor = conn.execute("""
                UPDATE saved_quotes
                SET bill_to = ?, editable = ?, priced = ?, updated_at = ?, version = version + 1
                WHERE number = ? AND version = ?
            """, (bill_to, json.dumps(editable), json.dumps(result), updated_at, number, version))
            if not cursor.rowcount:
                return None
            version += 1
    return {"number": number, "version": version}
