"""Local web app for framing quotations."""

from __future__ import annotations

from contextlib import closing
from io import BytesIO
from math import isfinite

from flask import Flask, jsonify, request, send_file, send_from_directory

from import_prices import connect, ensure_database
from pricing import calculate_quote, get_board, get_moulding, money, search_boards, search_mouldings
from quote_pdf import issue_quote_pdf

app = Flask(__name__, static_folder="static", static_url_path="/static")


def db():
    ensure_database()
    return connect()


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/health")
def health():
    conn = db()
    mouldings = conn.execute("SELECT COUNT(*) FROM mouldings").fetchone()[0]
    boards = conn.execute("SELECT COUNT(*) FROM boards").fetchone()[0]
    conn.close()
    return jsonify({"ok": True, "mouldings": mouldings, "boards": boards})


@app.get("/api/mouldings")
def mouldings():
    query = request.args.get("q", "").strip()
    conn = db()
    if len(query) < 1:
        conn.close()
        return jsonify([])
    rows = search_mouldings(conn, query)
    conn.close()
    return jsonify(rows)


@app.get("/api/boards")
def boards():
    query = request.args.get("q", "").strip()
    conn = db()
    if len(query) < 1:
        conn.close()
        return jsonify([])
    rows = search_boards(conn, query)
    conn.close()
    return jsonify(rows)


@app.get("/api/mouldings/<code>")
def moulding_detail(code: str):
    conn = db()
    row = get_moulding(conn, code)
    conn.close()
    if not row:
        return jsonify({"error": "not found"}), 404
    return jsonify(row)


@app.get("/api/boards/<code>")
def board_detail(code: str):
    conn = db()
    row = get_board(conn, code)
    conn.close()
    if not row:
        return jsonify({"error": "not found"}), 404
    return jsonify(row)


def price_frame(conn, frame):
    if not isinstance(frame, dict):
        return {"ok": False, "errors": ["Enter the frame details."]}
    try:
        dimensions = {key: float(frame.get(key) or 0) for key in ("width_mm", "height_mm")}
        if not all(isfinite(value) for value in dimensions.values()):
            raise ValueError("Dimensions must be finite")
    except (TypeError, ValueError, OverflowError):
        return {"ok": False, "errors": ["Frame dimensions must be numbers."]}
    for key in ("frame_code", "mount_code"):
        if key in frame and not isinstance(frame[key], str):
            return {"ok": False, "errors": ["Frame and mount board codes must be text."]}
    return calculate_quote(conn, {**frame, **dimensions})


def price_request(payload):
    if not isinstance(payload, dict):
        return {"ok": False, "errors": ["Quote details must be an object."]}
    frames = payload.get("frames", [payload])
    if not isinstance(frames, list) or not frames:
        return {"ok": False, "errors": ["Add at least one frame to the quote."]}

    with closing(db()) as conn:
        items = [price_frame(conn, frame) for frame in frames]
    if "frames" not in payload:
        return items[0]

    errors = [
        f"Frame {number}: {error}"
        for number, item in enumerate(items, 1)
        for error in item.get("errors", [])
    ]
    return {
        "ok": not errors,
        "items": items,
        "errors": errors,
        "totals": {"quote": money(sum(item["totals"]["quote"] for item in items if item["ok"]))},
    }


@app.post("/api/quote")
def quote():
    result = price_request(request.get_json(silent=True))
    return jsonify(result), 200 if result["ok"] else 400


@app.post("/api/quote.pdf")
def quote_pdf():
    payload = request.get_json(silent=True)
    result = price_request(payload)
    if not result["ok"]:
        return jsonify(result), 400

    number, pdf = issue_quote_pdf(result, str(payload.get("bill_to") or ""))
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{number}.pdf",
    )


if __name__ == "__main__":
    ensure_database()
    app.run(host="127.0.0.1", port=5055, debug=True)
