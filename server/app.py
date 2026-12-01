from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

import json
import time

from flask import Flask, Response, abort, jsonify, request, send_from_directory

from server import analysis, auth, db
from server.chat import iter_chat, run_chat
from server.config import BOOTSTRAP_PASSWORD, BOOTSTRAP_USERNAME, HOST, PORT
from server.mcp_http import mcp_response
from server.sync import IncompleteSyncError, parse_match_time, scrape_since

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIST = ROOT / "frontend" / "dist"
app = Flask(__name__)


@app.after_request
def add_cors(response):
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response


@app.route("/api/<path:_rest>", methods=["OPTIONS"])
def api_preflight(_rest: str):
    return ("", 204)


@app.get("/api/health")
def api_health():
    return jsonify({"ok": True})


@app.get("/api/auth/me")
def api_auth_me():
    user = auth.current_user()
    if not user:
        return jsonify({"user": None}), 401
    return jsonify({"user": user})


@app.post("/api/auth/login")
def api_auth_login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    if not auth.credentials_match(username, password):
        return jsonify({"error": "账号或密码不正确"}), 401
    token = auth.issue_session(username)
    response = jsonify({"user": username})
    return auth.attach_session(response, token)


@app.post("/api/auth/users")
def api_auth_users():
    denied = auth.require_login()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    if not username or not password:
        return jsonify({"error": "账号和密码都要填"}), 400
    if len(username) > 64 or len(password) < 6:
        return jsonify({"error": "账号不超过 64 个字符，密码至少 6 位"}), 400
    db.init_schema()
    created = db.insert_user(username, auth.hash_password(password))
    if not created:
        return jsonify({"error": "这个账号已经有人用了"}), 409
    return jsonify({"user": username}), 201


@app.post("/api/auth/logout")
def api_auth_logout():
    auth.drop_session(request.cookies.get("async_match_session"))
    response = jsonify({"ok": True})
    return auth.clear_session(response)


@app.get("/api/matches")
def api_matches():
    denied = auth.require_login()
    if denied:
        return denied
    matches = db.list_matches()
    latest = db.latest_played_at()
    return jsonify(
        {
            "matches": matches,
            "count": len(matches),
            "latest": latest.isoformat().replace("+00:00", "Z") if latest else None,
            "last_synced_at": db.last_synced_at(),
        }
    )


@app.get("/api/analysis")
@app.get("/api/matches/page")
def api_match_analysis():
    denied = auth.require_login()
    if denied:
        return denied
    page_only = request.path.endswith("/page")
    try:
        scope = analysis.parse_scope(request.args)
        before = analysis.parse_cursor(request.args.get("cursor")) if page_only else None
    except (ValueError, OverflowError) as exc:
        return jsonify({"error": "请求参数有误", "detail": str(exc)}), 400
    with db.connect() as conn:
        result = analysis.match_page(conn, scope, before) if page_only else analysis.analysis_view(conn, scope)
    return jsonify(result)


def _chat_payload():
    data = request.get_json(silent=True) or {}
    message = data.get("message")
    messages = data.get("messages")
    return (
        str(message or "") if message else None,
        messages if isinstance(messages, list) else None,
    )


@app.post("/api/chat/stream")
def api_chat_stream():
    denied = auth.require_login()
    if denied:
        return denied
    message, messages = _chat_payload()

    def body():
        try:
            events = iter_chat(message=message, messages=messages)
        except ValueError as exc:
            events = [{"type": "error", "error": str(exc)}]
        except RuntimeError as exc:
            events = [{"type": "error", "error": str(exc)}]
        except Exception as exc:  # noqa: BLE001
            events = [{"type": "error", "error": f"Grok 调用失败：{exc}"}]
        for event in events:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode()
            if event.get("type") == "delta":
                time.sleep(0.045)

    return Response(
        body(),
        mimetype="text/event-stream",
        direct_passthrough=True,
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat")
def api_chat():
    denied = auth.require_login()
    if denied:
        return denied
    message, messages = _chat_payload()
    try:
        result = run_chat(message=message, messages=messages)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Grok 调用失败：{exc}"}), 502


@app.route("/mcp", methods=["GET", "POST", "OPTIONS"])
def mcp_endpoint():
    if request.method == "OPTIONS":
        return ("", 204)
    return mcp_response()


@app.post("/api/sync")
def api_sync():
    denied = auth.require_login()
    if denied:
        return denied
    watermark = db.latest_played_at()
    try:
        scraped = scrape_since(watermark, max_pages=80)
    except IncompleteSyncError as exc:
        return jsonify({"error": str(exc)}), 502
    inserted, skipped = db.save_match_sync(scraped, parse_match_time)
    if inserted:
        analysis.invalidate_cache()
    latest = db.latest_played_at()
    total = db.match_count()
    return jsonify(
        {
            "watermark": watermark.isoformat().replace("+00:00", "Z") if watermark else None,
            "scanned": len(scraped),
            "inserted": inserted,
            "skipped": skipped,
            "latest": latest.isoformat().replace("+00:00", "Z") if latest else None,
            "total": total,
            "last_synced_at": db.last_synced_at(),
        }
    )


_PUBLIC_FILES = {"favicon.svg", "icons.svg"}


def _login_redirect():
    target = request.full_path if request.query_string else request.path
    if target.endswith("?"):
        target = target[:-1]
    dest = "/login"
    if target not in {"", "/", "/login"}:
        dest = "/login?" + urlencode({"redirect": target})
    return "", 302, {"Location": dest}


def _is_public_asset(path: str) -> bool:
    if path in _PUBLIC_FILES or path.startswith("assets/"):
        return True
    return path.rsplit(".", 1)[-1] in {"js", "css", "svg", "png", "ico", "woff2", "map"}


@app.get("/", defaults={"path": ""})
@app.get("/<path:path>")
def spa(path: str):
    if path.startswith("api/"):
        abort(404)
    if path != "login" and not _is_public_asset(path) and not auth.current_user():
        return _login_redirect()
    if not FRONTEND_DIST.exists():
        return (
            jsonify(
                {
                    "error": "frontend not built",
                    "hint": "cd frontend && npm install && npm run build",
                }
            ),
            503,
        )
    target = FRONTEND_DIST / path
    if path and target.is_file():
        return send_from_directory(FRONTEND_DIST, path)
    return send_from_directory(FRONTEND_DIST, "index.html")


def ensure_bootstrap_user() -> None:
    db.init_schema()
    if db.user_count() > 0:
        return
    db.insert_user(BOOTSTRAP_USERNAME, auth.hash_password(BOOTSTRAP_PASSWORD))


def main() -> None:
    ensure_bootstrap_user()
    app.run(host=HOST, port=PORT, debug=False)


ensure_bootstrap_user()


if __name__ == "__main__":
    main()
