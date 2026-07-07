#!/usr/bin/env python3
"""One-time Etsy OAuth 2.0 (PKCE) bootstrap.

Run this once to turn your Etsy app's keystring into an access_token +
refresh_token you can drop into .env. It:

  1. builds the Etsy authorization URL and opens it in your browser,
  2. spins up a tiny local server to catch the redirect + auth code,
  3. exchanges the code for tokens,
  4. prints the tokens and your shop_id so you can paste them into .env.

Prereqs in .env (or environment): ETSY_API_KEY, ETSY_OAUTH_REDIRECT
(defaults to http://localhost:3003/callback — this exact URL must be listed
as a callback URL in your Etsy app settings).

Usage:  python scripts/etsy_oauth_setup.py
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import os
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

AUTH_URL = "https://www.etsy.com/oauth/connect"
TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"
SCOPES = "listings_r listings_w shops_r shops_w"

API_KEY = os.getenv("ETSY_API_KEY", "")
REDIRECT = os.getenv("ETSY_OAUTH_REDIRECT", "http://localhost:3003/callback")

_captured: dict[str, str] = {}


def _pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return verifier, challenge


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        if "code" in params:
            _captured["code"] = params["code"][0]
            _captured["state"] = params.get("state", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Authorized. You can close this tab.</h2>")
        else:
            self.send_response(400)
            self.end_headers()

    def log_message(self, *args):  # silence server logs
        pass


def main() -> int:
    if not API_KEY:
        print("ERROR: ETSY_API_KEY not set (put it in .env). Aborting.", file=sys.stderr)
        return 1

    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(16)
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": API_KEY,
            "redirect_uri": REDIRECT,
            "scope": SCOPES,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    auth_link = f"{AUTH_URL}?{query}"

    parsed = urllib.parse.urlparse(REDIRECT)
    host, port = parsed.hostname or "localhost", parsed.port or 3003
    server = http.server.HTTPServer((host, port), _Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()

    print("\nOpen this URL to authorize (also trying your browser):\n")
    print(auth_link, "\n")
    try:
        webbrowser.open(auth_link)
    except Exception:
        pass

    print(f"Waiting for the redirect to {REDIRECT} ...")
    server_thread_timeout = 300
    server.socket.settimeout(server_thread_timeout)
    while "code" not in _captured:
        threading.Event().wait(0.5)

    if _captured.get("state") != state:
        print("ERROR: state mismatch — possible CSRF. Aborting.", file=sys.stderr)
        return 1

    print("Got auth code, exchanging for tokens...")
    resp = requests.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": API_KEY,
            "redirect_uri": REDIRECT,
            "code": _captured["code"],
            "code_verifier": verifier,
        },
        timeout=60,
    )
    if resp.status_code >= 400:
        print(f"ERROR: token exchange failed {resp.status_code}: {resp.text}", file=sys.stderr)
        return 1
    tokens = resp.json()
    access, refresh = tokens["access_token"], tokens.get("refresh_token", "")

    # resolve shop id for convenience
    shop_id = ""
    try:
        user_id = access.split(".")[0]  # Etsy tokens are "<user_id>.<...>"
        r = requests.get(
            f"https://openapi.etsy.com/v3/application/users/{user_id}/shops",
            headers={"x-api-key": API_KEY, "Authorization": f"Bearer {access}"},
            timeout=60,
        )
        if r.ok:
            body = r.json()
            shop = body.get("results", [body])[0] if isinstance(body, dict) else body
            shop_id = str(shop.get("shop_id", ""))
    except Exception:
        pass

    print("\n" + "=" * 60)
    print("SUCCESS — paste these into your .env:\n")
    print(f"ETSY_ACCESS_TOKEN={access}")
    print(f"ETSY_REFRESH_TOKEN={refresh}")
    if shop_id:
        print(f"ETSY_SHOP_ID={shop_id}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
