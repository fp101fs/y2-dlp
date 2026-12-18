"""A small client for an OpenAI-compatible chat endpoint, for any part of
y2-dlp that wants a language model: the phone page's Chat tab today, tag
fixing later.

The default is Kilo Code's keyless gateway (free models, no key, no
account); the endpoint and model are settings (config.json, the Chat tab).

    from y2_dlp import ai
    client = ai.Client.from_config(cfg)
    text = client.ask("Which genre is this artist?", system="Answer in one word.")
    tags = client.ask_json("Fix these tags: ...")    # a dict or list

Every failure is an AiError, short enough to show on the page: TimedOut
after TIMEOUT seconds of silence or MAX_TIME in all, RateLimited for HTTP 429 or a "rate limit" error,
BadAnswer when it answers but not usably (empty, unreadable, not JSON).
After a rate limit, calls to that endpoint fail at once, without asking
it, until its Retry-After (or COOLDOWN seconds) has passed."""

from __future__ import annotations

import io
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from . import __version__

DEFAULT_ENDPOINT = "https://api.kilo.ai/api/gateway"
DEFAULT_MODEL = "kilo-auto/free"
USER_AGENT = f"y2-dlp/{__version__}"
# Replies stream in, so TIMEOUT is how long the AI may say nothing at all
# (keep-alives count); MAX_TIME caps a whole answer. kilo-auto/free routes
# to reasoning models that think 30-60 s over a longer question (measured
# 2026-12-18). The page waits a little longer than MAX_TIME.
TIMEOUT = 30.0
MAX_TIME = 120.0
COOLDOWN = 60.0
MAX_COOLDOWN = 600.0
ROLES = ("system", "user", "assistant")
# A chat from the page is cut to its last turns, each to a sane size.
MAX_MESSAGES = 40
MAX_CHARS = 8000


class AiError(Exception):
    """The model could not answer; str() is fit for the page."""


class RateLimited(AiError):
    def __init__(self, wait: float) -> None:
        self.wait = wait
        super().__init__(f"The AI is busy (rate limited); try again in {_say_wait(wait)}")


class TimedOut(AiError):
    pass


class BadAnswer(AiError):
    """The AI answered, but not usably (unreadable, empty, not JSON)."""


def _say_wait(seconds: float) -> str:
    s = max(1, round(seconds))
    return f"{s} s" if s < 90 else f"{round(s / 60)} min"


# endpoint -> time.monotonic() when it may be asked again; shared by every Client.
_cooldowns: dict[str, float] = {}
_cooldowns_lock = threading.Lock()


def _retry_after(exc: urllib.error.HTTPError) -> float:
    try:
        wait = float((exc.headers or {}).get("Retry-After") or COOLDOWN)
    except (TypeError, ValueError):
        wait = COOLDOWN
    return min(max(wait, 1.0), MAX_COOLDOWN)


def _is_timeout(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower()


def check_endpoint(url: str) -> str:
    """The base URL ("…/v1" or the like); /chat/completions is added to it."""
    cleaned = (url or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(cleaned)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("The endpoint must be an http:// or https:// address")
    if cleaned.endswith("/chat/completions"):
        cleaned = cleaned[: -len("/chat/completions")]
    return cleaned


def check_model(model: str) -> str:
    cleaned = (model or "").strip()
    if not cleaned or len(cleaned) > 200 or any(c.isspace() for c in cleaned):
        raise ValueError("Give a model name, such as kilo-auto/free")
    return cleaned


def clean_messages(messages: Any) -> list[dict[str, str]]:
    """[{role, content}] from untrusted input: known roles, text only, the last turns."""
    if not isinstance(messages, list) or not messages:
        raise ValueError("Say something first")
    out = []
    for m in messages[-MAX_MESSAGES:]:
        if not isinstance(m, dict) or m.get("role") not in ROLES:
            raise ValueError("Each message needs a role: system, user or assistant")
        out.append({"role": str(m["role"]), "content": str(m.get("content") or "")[:MAX_CHARS]})
    return out


def _post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> bytes:
    """POSTs a streamed chat and returns it as one ordinary (non-streamed)
    completion. An endpoint that ignores "stream" answers plain JSON, kept as is."""
    req = urllib.request.Request(url, data=json.dumps({**payload, "stream": True}).encode("utf-8"),
                                 headers={**headers, "Accept": "text/event-stream, application/json"}, method="POST")
    deadline = time.monotonic() + MAX_TIME
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if "text/event-stream" not in (resp.headers.get("Content-Type") or ""):
            return resp.read()
        parts: list[str] = []
        for line in resp:  # each read waits at most `timeout`
            if time.monotonic() > deadline:
                raise TimeoutError("timed out")
            text = line.decode("utf-8", "replace").strip()
            if not text.startswith("data:"):
                continue  # blank lines and ": keep-alive" comments
            data = text[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if isinstance(chunk.get("error"), dict):  # failed after the 200 went out
                err = chunk["error"]
                code = err.get("code") if isinstance(err.get("code"), int) else 502
                raise urllib.error.HTTPError(url, code, "stream error", resp.headers,
                                             io.BytesIO(json.dumps(chunk).encode()))
            for choice in chunk.get("choices") or []:
                parts.append(str((choice.get("delta") or {}).get("content") or ""))
    return json.dumps({"choices": [{"message": {"role": "assistant", "content": "".join(parts)}}]}).encode()


class Client:
    def __init__(
        self,
        endpoint: str = DEFAULT_ENDPOINT,
        model: str = DEFAULT_MODEL,
        api_key: str = "",
        timeout: float = TIMEOUT,
        post: Callable[[str, dict[str, Any], dict[str, str], float], bytes] = _post,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.endpoint = check_endpoint(endpoint)
        self.model = check_model(model)
        self.api_key = api_key
        self.timeout = timeout
        self._post = post
        self._clock = clock

    @classmethod
    def from_config(cls, cfg: Any, **kw: Any) -> "Client":
        return cls(getattr(cfg, "ai_endpoint", DEFAULT_ENDPOINT), getattr(cfg, "ai_model", DEFAULT_MODEL),
                   getattr(cfg, "ai_api_key", ""), **kw)

    def chat(self, messages: list[dict[str, str]], temperature: float | None = None) -> str:
        """The assistant's reply to a list of {role, content} messages."""
        payload: dict[str, Any] = {"model": self.model, "messages": clean_messages(messages)}
        if temperature is not None:
            payload["temperature"] = temperature
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        now = self._clock()
        with _cooldowns_lock:
            until = _cooldowns.get(self.endpoint, 0.0)
        if until > now:
            raise RateLimited(until - now)
        try:
            raw = self._post(self.endpoint + "/chat/completions", payload, headers, self.timeout)
        except urllib.error.HTTPError as exc:
            detail = _error_text(exc)
            if exc.code == 429 or "rate limit" in detail.lower():
                wait = _retry_after(exc)
                with _cooldowns_lock:
                    _cooldowns[self.endpoint] = self._clock() + wait
                raise RateLimited(wait) from exc
            raise AiError(f"The AI answered HTTP {exc.code}" + (f": {detail}" if detail else "")) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if _is_timeout(exc):
                raise TimedOut("The AI took too long to answer; try again") from exc
            reason = str(getattr(exc, "reason", exc)) or type(exc).__name__
            raise AiError(f"Could not reach the AI ({reason}); is Wi-Fi on?") from exc
        with _cooldowns_lock:
            _cooldowns.pop(self.endpoint, None)
        return _reply_text(raw)

    def ask(self, prompt: str, system: str | None = None, temperature: float | None = None) -> str:
        messages = [{"role": "system", "content": system}] if system else []
        messages.append({"role": "user", "content": prompt})
        return self.chat(messages, temperature)

    def ask_json(self, prompt: str, system: str | None = None) -> Any:
        """A JSON answer (the first {...} or [...] in the reply, fences allowed)."""
        rule = "Answer with JSON only, no other text."
        return parse_json(self.ask(prompt, f"{system}\n\n{rule}" if system else rule, temperature=0))


def _error_text(exc: urllib.error.HTTPError) -> str:
    try:
        data = json.loads(exc.read().decode("utf-8", "replace"))
        err = data.get("error") if isinstance(data, dict) else None
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg or "")[:200]
    except (OSError, ValueError, AttributeError):
        return ""


def _reply_text(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise BadAnswer("The AI's answer was not readable") from exc
    if isinstance(text, list):  # content parts
        text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
    text = str(text or "").strip()
    if not text:
        raise BadAnswer("The AI gave an empty answer; try again")
    return text


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json(text: str) -> Any:
    fenced = _FENCE.search(text)
    body = fenced.group(1) if fenced else text
    starts = [i for i in (body.find("{"), body.find("[")) if i >= 0]
    if not starts:
        raise BadAnswer("The AI did not answer in JSON")
    try:
        value, _ = json.JSONDecoder().raw_decode(body[min(starts):])
    except ValueError as exc:
        raise BadAnswer("The AI did not answer in JSON") from exc
    return value
