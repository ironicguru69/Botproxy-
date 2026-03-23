"""
Render Telegram Proxy (Flask)

InfinityFree free hosting blocks outbound calls to Telegram.
So the website sends address data to this proxy, and this proxy forwards to Telegram.

Endpoints:
- GET /healthz
- POST /notify-address

Security:
- requires header: x-proxy-secret: <PROXY_SECRET>

ENV:
- PROXY_SECRET (required)
- BOT_TOKEN (optional default)
- CHAT_ID   (optional default)

Request JSON:
{
  "action": "saved",
  "ts": "...",
  "bot_token": "optional override",
  "chat_id": "optional override",
  "address": {...}
}
"""
from __future__ import annotations

import os
from typing import Any, Dict

import requests
from flask import Flask, jsonify, request

APP = Flask(__name__)


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _require_secret() -> tuple[bool, str]:
    expected = _env("PROXY_SECRET")
    if not expected:
        return False, "Missing PROXY_SECRET on server"
    got = (request.headers.get("x-proxy-secret") or "").strip()
    if not got or got != expected:
        return False, "Unauthorized"
    return True, ""


def _telegram_send(token: str, chat_id: str, text: str) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
        },
        timeout=12,
    )
    try:
        return resp.json()
    except Exception:
        return {"ok": False, "error": f"Invalid Telegram response: {resp.text[:200]}"}


@APP.get("/healthz")
def healthz():
    return jsonify({"ok": True})


@APP.post("/notify-address")
def notify_address():
    ok, err = _require_secret()
    if not ok:
        return jsonify({"ok": False, "error": err}), 403

    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Invalid JSON"}), 400

    addr = payload.get("address")
    if not isinstance(addr, dict):
        return jsonify({"ok": False, "error": "Missing address object"}), 400

    token = (payload.get("bot_token") or _env("BOT_TOKEN")).strip()
    chat_id = (payload.get("chat_id") or _env("CHAT_ID")).strip()
    if not token or not chat_id:
        return jsonify({"ok": False, "error": "BOT_TOKEN/CHAT_ID not provided"}), 400

    action = str(payload.get("action") or "saved").strip()
    ts = str(payload.get("ts") or "").strip()

    def g(k: str) -> str:
        v = addr.get(k, "")
        return str(v).strip()

    full = ", ".join([p for p in [
        g("flat"),
        g("area"),
        (f"Near {g('landmark')}" if g("landmark") else ""),
        g("city"),
        g("state"),
        (f"- {g('pin')}" if g("pin") else ""),
    ] if p])

    lines = [
        f"📦 Address {action}",
        "",
        f"Name: {g('name') or '-'}",
        f"Phone: {g('phone') or '-'}",
        f"Type: {g('type') or '-'}" + (" (DEFAULT)" if addr.get("isDefault") else ""),
        f"Address: {full or '-'}",
    ]
    if ts:
        lines += ["", f"Time: {ts}"]
    text = "\n".join(lines)

    tg = _telegram_send(token, chat_id, text)
    if not tg.get("ok"):
        return jsonify({"ok": False, "error": tg.get("description") or tg.get("error") or tg}), 502
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(_env("PORT", "8080") or "8080")
    APP.run(host="0.0.0.0", port=port)
