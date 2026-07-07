"""Thin OpenRouter client covering the two things this project needs:

  1. chat()          -> text / JSON reasoning (niche expansion, gap analysis,
                        listing copy). OpenAI-compatible chat completions.
  2. generate_image()-> design/artwork generation via an image-capable model.

OpenRouter is OpenAI-compatible, so chat is a normal /chat/completions call.
Image generation goes through the same endpoint using an image-capable model
and `modalities: ["image","text"]`; the model returns image data URLs on
`choices[0].message.images`. This keeps us to a single dependency (requests)
and a single API key for both text and images.

Docs: https://openrouter.ai/docs  (Image API: /blog/announcements/image-api)
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass

import requests
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterError(RuntimeError):
    """Raised for non-retryable API errors (bad request, auth, etc.)."""


class _RetryableError(RuntimeError):
    """Transient error (5xx / 429 / network) worth retrying."""


@dataclass
class GeneratedImage:
    data: bytes
    mime_type: str = "image/png"


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        llm_model: str,
        image_model: str,
        app_url: str = "",
        app_title: str = "Etsy Niche Automation",
        timeout: int = 120,
    ) -> None:
        if not api_key:
            raise OpenRouterError(
                "OPENROUTER_API_KEY is not set. Add it to .env or run with --dry-run."
            )
        self.api_key = api_key
        self.llm_model = llm_model
        self.image_model = image_model
        self.timeout = timeout
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # OpenRouter uses these to attribute traffic; harmless if empty.
            "HTTP-Referer": app_url,
            "X-Title": app_title,
        }

    # ---- low level -------------------------------------------------------
    @retry(
        retry=retry_if_exception_type((_RetryableError, requests.RequestException)),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(
            f"{BASE_URL}{path}",
            headers=self._headers,
            json=payload,
            timeout=self.timeout,
        )
        if resp.status_code in (429, 500, 502, 503, 504):
            raise _RetryableError(f"OpenRouter {resp.status_code}: {resp.text[:200]}")
        if resp.status_code >= 400:
            raise OpenRouterError(f"OpenRouter {resp.status_code}: {resp.text[:500]}")
        return resp.json()

    # ---- text ------------------------------------------------------------
    def chat(
        self,
        prompt: str,
        system: str | None = None,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        data = self._post(
            "/chat/completions",
            {
                "model": model or self.llm_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise OpenRouterError(f"Unexpected chat response shape: {data}") from exc

    def chat_json(
        self,
        prompt: str,
        system: str | None = None,
        model: str | None = None,
        temperature: float = 0.4,
        max_tokens: int = 2000,
    ) -> object:
        """Chat call that expects a JSON object/array back. Tolerates models
        that wrap JSON in prose or ```json fences."""
        raw = self.chat(
            prompt
            + "\n\nRespond with ONLY valid JSON. No prose, no code fences.",
            system=system,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return _extract_json(raw)

    # ---- images ----------------------------------------------------------
    def generate_image(self, prompt: str, model: str | None = None) -> GeneratedImage:
        """Generate a single image from a text prompt using an image-capable
        model. Returns raw bytes ready to write to disk."""
        data = self._post(
            "/chat/completions",
            {
                "model": model or self.image_model,
                "modalities": ["image", "text"],
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        try:
            images = data["choices"][0]["message"].get("images") or []
            if not images:
                raise OpenRouterError(
                    f"Image model returned no image. Response: {json.dumps(data)[:400]}"
                )
            url = images[0]["image_url"]["url"]
        except (KeyError, IndexError) as exc:
            raise OpenRouterError(f"Unexpected image response shape: {data}") from exc
        return _decode_data_url(url)


def _extract_json(text: str) -> object:
    text = text.strip()
    # strip ```json ... ``` fences if present
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # last resort: grab the outermost {...} or [...] block
        match = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
        if match:
            return json.loads(match.group(1))
        raise OpenRouterError(f"Could not parse JSON from model output:\n{text[:500]}")


def _decode_data_url(url: str) -> GeneratedImage:
    # e.g. "data:image/png;base64,AAAA..."
    m = re.match(r"data:(?P<mime>[^;]+);base64,(?P<b64>.+)", url, re.DOTALL)
    if m:
        return GeneratedImage(
            data=base64.b64decode(m.group("b64")),
            mime_type=m.group("mime"),
        )
    # some providers return a plain https URL instead of a data URL
    if url.startswith("http"):
        resp = requests.get(url, timeout=120)
        resp.raise_for_status()
        return GeneratedImage(
            data=resp.content,
            mime_type=resp.headers.get("Content-Type", "image/png"),
        )
    raise OpenRouterError(f"Unrecognized image url format: {url[:80]}")
