"""Local web app for framing quotations."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta
from functools import wraps
from io import BytesIO
import json
import os
from math import isfinite

from flask import Flask, jsonify, request, send_file, send_from_directory, session

from import_prices import connect, ensure_database
from pricing import calculate_quote, get_board, get_moulding, money, search_boards, search_mouldings
from quote_archive import find_quotes, read_quote, save_quote
from quote_pdf import build_quote_pdf, issue_quote_pdf
from werkzeug.security import check_password_hash

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config.update(
    SECRET_KEY=os.environ.get("FRAMING_SESSION_SECRET"),
    ARCHIVE_PASSWORD_HASH=os.environ.get("FRAMING_ARCHIVE_PASSWORD_HASH"),
    SESSION_COOKIE_SECURE=os.environ.get("FRAMING_SECURE_COOKIE") == "1",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
)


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
    return pdf_download(number, pdf)


def pdf_download(number, pdf):
    return send_file(
        BytesIO(pdf),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{number}.pdf",
    )


def archive_sign_in_required(view):
    @wraps(view)
    def protected(*args, **kwargs):
        if not session.get("archive_user"):
            return jsonify({"error": "Sign in to access saved quotes."}), 401
        return view(*args, **kwargs)
    return protected


@app.after_request
def private_archive_response(response):
    if request.path.startswith("/api/archive"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/archive/session")
def archive_session():
    return jsonify({"signed_in": bool(session.get("archive_user"))})


@app.post("/api/archive/session")
def archive_sign_in():
    password_hash = app.config["ARCHIVE_PASSWORD_HASH"]
    if not app.secret_key or not password_hash:
        return jsonify({"error": "Archive sign-in is unavailable."}), 503
    payload = request.get_json(silent=True)
    password = payload.get("password") if isinstance(payload, dict) else None
    if not isinstance(password, str) or len(password) > 256:
        return jsonify({"error": "Enter the archive password."}), 400
    if not check_password_hash(password_hash, password):
        return jsonify({"error": "Incorrect archive password."}), 401
    session.clear()
    session.permanent = True
    session["archive_user"] = True
    return jsonify({"signed_in": True})


@app.delete("/api/archive/session")
@archive_sign_in_required
def archive_sign_out():
    session.clear()
    return jsonify({"signed_in": False})


@app.get("/api/archive/quotes")
@archive_sign_in_required
def archive_list():
    return jsonify(find_quotes(request.args.get("q", "").strip()[:200]))


@app.get("/api/archive/quotes/<number>")
@archive_sign_in_required
def archive_open(number):
    saved = read_quote(number)
    if saved is None:
        return jsonify({"error": "Quote not found."}), 404
    return jsonify({
        **json.loads(saved["editable"]),
        "number": number,
        "version": saved["version"],
    })


@app.post("/api/archive/quotes")
@archive_sign_in_required
def archive_save():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("frames"), list):
        return jsonify({"error": "Enter the frame details before saving."}), 400
    if not isinstance(payload.get("bill_to", ""), str):
        return jsonify({"error": "Bill To must be text."}), 400
    number, version = payload.get("number"), payload.get("version")
    if number is not None and (not isinstance(number, str) or type(version) is not int):
        return jsonify({"error": "Reopen the quote before saving."}), 400
    result = price_request(payload)
    if not result["ok"]:
        return jsonify({"error": " ".join(result["errors"])}), 400
    saved = save_quote(payload, result, number, version)
    if saved is None:
        return jsonify({"error": "This quote changed since you opened it. Reopen it before saving."}), 409
    return jsonify(saved)


@app.get("/api/archive/quotes/<number>/pdf")
@archive_sign_in_required
def archive_pdf(number):
    saved = read_quote(number)
    if saved is None:
        return jsonify({"error": "Quote not found."}), 404
    date = datetime.fromisoformat(saved["updated_at"]).strftime("%d %b %Y")
    return pdf_download(number, build_quote_pdf(json.loads(saved["priced"]), saved["bill_to"], number, date))


if __name__ == "__main__":
    ensure_database()
    app.run(host="127.0.0.1", port=5055, debug=True)
