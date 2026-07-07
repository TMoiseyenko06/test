"""Authenticated Etsy Open API v3 client.

Handles the two auth headers every write call needs (x-api-key + Bearer
token) and transparently refreshes the OAuth access token when it 401s.

Getting the first token pair is a one-time interactive step handled by
scripts/etsy_oauth_setup.py (PKCE flow). This client just consumes the
tokens and keeps them fresh during a run.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

API_BASE = "https://openapi.etsy.com/v3/application"
TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"


class EtsyError(RuntimeError):
    pass


class EtsyClient:
    def __init__(
        self,
        api_key: str,
        access_token: str,
        refresh_token: str = "",
        shop_id: str = "",
        token_file: Path | None = None,
        timeout: int = 60,
    ) -> None:
        if not api_key or not access_token:
            raise EtsyError("Etsy api_key and access_token are required.")
        self.api_key = api_key
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.shop_id = shop_id
        self.token_file = token_file
        self.timeout = timeout

    # ---- headers ---------------------------------------------------------
    def _headers(self, json_body: bool = True) -> dict:
        h = {"x-api-key": self.api_key, "Authorization": f"Bearer {self.access_token}"}
        if json_body:
            h["Content-Type"] = "application/json"
        return h

    # ---- token refresh ---------------------------------------------------
    def refresh(self) -> None:
        if not self.refresh_token:
            raise EtsyError("Access token expired and no refresh_token available.")
        resp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": self.api_key,
                "refresh_token": self.refresh_token,
            },
            timeout=self.timeout,
        )
        if resp.status_code >= 400:
            raise EtsyError(f"Token refresh failed {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        self.access_token = data["access_token"]
        self.refresh_token = data.get("refresh_token", self.refresh_token)
        if self.token_file:
            self.token_file.write_text(
                json.dumps(
                    {"access_token": self.access_token, "refresh_token": self.refresh_token},
                    indent=2,
                )
            )

    # ---- core request with one auto-refresh retry ------------------------
    @retry(
        retry=retry_if_exception_type(requests.RequestException),
        wait=wait_exponential(multiplier=2, min=2, max=16),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        data: dict | None = None,
        files: dict | None = None,
        _retried_auth: bool = False,
    ) -> Any:
        url = f"{API_BASE}{path}"
        headers = self._headers(json_body=files is None and data is None)
        resp = requests.request(
            method,
            url,
            headers=headers,
            json=json_body if files is None and data is None else None,
            data=data,
            files=files,
            timeout=self.timeout,
        )
        if resp.status_code == 401 and not _retried_auth:
            self.refresh()
            return self._request(
                method, path, json_body=json_body, data=data, files=files, _retried_auth=True
            )
        if resp.status_code >= 400:
            raise EtsyError(f"{method} {path} -> {resp.status_code}: {resp.text[:500]}")
        if resp.headers.get("Content-Type", "").startswith("application/json"):
            return resp.json()
        return resp.content

    # ---- convenience verbs ----------------------------------------------
    def get(self, path: str) -> Any:
        return self._request("GET", path)

    def post(self, path: str, json_body: dict) -> Any:
        return self._request("POST", path, json_body=json_body)

    def patch(self, path: str, json_body: dict) -> Any:
        return self._request("PATCH", path, json_body=json_body)

    def post_multipart(self, path: str, data: dict, files: dict) -> Any:
        return self._request("POST", path, data=data, files=files)

    # ---- identity helpers -----------------------------------------------
    def get_me(self) -> dict:
        """Return the authenticated user (also resolves user_id -> shop)."""
        return self.get("/users/me")

    def resolve_shop_id(self) -> str:
        """Look up the shop id for the authenticated user if not already set."""
        if self.shop_id:
            return self.shop_id
        me = self.get_me()
        user_id = me.get("user_id") or me.get("shop_id")
        shops = self.get(f"/users/{user_id}/shops")
        # endpoint may return a single object or a results list
        shop = shops.get("results", [shops])[0] if isinstance(shops, dict) else shops
        self.shop_id = str(shop["shop_id"])
        return self.shop_id
