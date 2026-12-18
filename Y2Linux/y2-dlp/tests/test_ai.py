"""The chat client (y2_dlp/ai.py), its settings and the page's /api/chat."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from y2_dlp import ai, ipc
from y2_dlp.config import Config


class FakePost:
    def __init__(self, reply: Any = "hi", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def __call__(self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> bytes:
        self.calls.append((url, payload, headers))
        if self.error:
            raise self.error
        return json.dumps({"choices": [{"message": {"role": "assistant", "content": self.reply}}]}).encode()


def http_error(code: int, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    raw = io.BytesIO(json.dumps(body or {}).encode())
    return urllib.error.HTTPError("http://x", code, "err", headers or {}, raw)  # type: ignore[arg-type]


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class ClientTests(unittest.TestCase):
    def setUp(self) -> None:
        ai._cooldowns.clear()

    def tearDown(self) -> None:
        ai._cooldowns.clear()

    def test_rate_limit_waits_retry_after_without_asking_again(self) -> None:
        clock = Clock()
        limited = FakePost(error=http_error(429, headers={"Retry-After": "20"}))
        with self.assertRaisesRegex(ai.RateLimited, "20 s"):
            ai.Client(post=limited, clock=clock).ask("hi")
        fine = FakePost("ok")
        clock.now += 5
        with self.assertRaisesRegex(ai.RateLimited, "15 s"):
            ai.Client(post=fine, clock=clock).ask("hi")
        self.assertEqual(fine.calls, [])  # the endpoint was not asked
        other = ai.Client("https://other.example/v1", post=fine, clock=clock).ask("hi")
        self.assertEqual(other, "ok")  # another endpoint is not held back
        clock.now += 16
        self.assertEqual(ai.Client(post=fine, clock=clock).ask("hi"), "ok")

    def test_rate_limit_said_in_body_and_default_cooldown(self) -> None:
        post = FakePost(error=http_error(400, {"error": {"message": "Free tier rate limit exceeded"}}))
        with self.assertRaises(ai.RateLimited) as caught:
            ai.Client(post=post, clock=Clock()).ask("hi")
        self.assertEqual(caught.exception.wait, ai.COOLDOWN)

    def test_timeout_is_its_own_error(self) -> None:
        for err in (TimeoutError("timed out"), urllib.error.URLError(TimeoutError("timed out"))):
            with self.assertRaisesRegex(ai.TimedOut, "too long"):
                ai.Client(post=FakePost(error=err)).ask("hi")
        self.assertEqual(ai.TIMEOUT, 30.0)
    def test_posts_openai_chat_to_default_gateway(self) -> None:
        post = FakePost("Hello!")
        reply = ai.Client(post=post).ask("hi", system="be brief")
        self.assertEqual(reply, "Hello!")
        url, payload, headers = post.calls[0]
        self.assertEqual(url, "https://api.kilo.ai/api/gateway/chat/completions")
        self.assertEqual(payload["model"], "kilo-auto/free")
        self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
        self.assertNotIn("Authorization", headers)

    def test_key_is_sent_only_when_set(self) -> None:
        post = FakePost()
        ai.Client("https://example.com/v1/", "m", api_key="k", post=post).ask("hi")
        self.assertEqual(post.calls[0][0], "https://example.com/v1/chat/completions")
        self.assertEqual(post.calls[0][2]["Authorization"], "Bearer k")

    def test_endpoint_and_model_checks(self) -> None:
        self.assertEqual(ai.check_endpoint("https://h/v1/chat/completions"), "https://h/v1")
        for bad in ("", "ftp://h", "h/v1", "https://"):
            with self.assertRaises(ValueError):
                ai.check_endpoint(bad)
        with self.assertRaises(ValueError):
            ai.check_model("two words")

    def test_errors_are_short_and_typed(self) -> None:
        with self.assertRaises(ai.RateLimited):
            ai.Client(post=FakePost(error=http_error(429))).ask("hi")
        ai._cooldowns.clear()  # the 429 holds the endpoint back; the next cases need it asked
        with self.assertRaisesRegex(ai.AiError, "HTTP 500: boom"):
            ai.Client(post=FakePost(error=http_error(500, {"error": {"message": "boom"}}))).ask("hi")
        with self.assertRaisesRegex(ai.AiError, "Wi-Fi"):
            ai.Client(post=FakePost(error=urllib.error.URLError("no route"))).ask("hi")
        with self.assertRaisesRegex(ai.AiError, "empty"):
            ai.Client(post=FakePost("  ")).ask("hi")

    def test_messages_are_cleaned(self) -> None:
        long = [{"role": "user", "content": "x" * 9000}] * 50
        cleaned = ai.clean_messages(long)
        self.assertEqual(len(cleaned), ai.MAX_MESSAGES)
        self.assertEqual(len(cleaned[0]["content"]), ai.MAX_CHARS)
        for bad in ([], None, [{"role": "tool", "content": "x"}], ["hi"]):
            with self.assertRaises(ValueError):
                ai.clean_messages(bad)

    def test_ask_json_reads_fenced_or_bare_json(self) -> None:
        self.assertEqual(ai.Client(post=FakePost('```json\n{"genre": "Rock"}\n```')).ask_json("x"), {"genre": "Rock"})
        self.assertEqual(ai.Client(post=FakePost('Sure: [1, 2] done')).ask_json("x"), [1, 2])
        with self.assertRaises(ai.AiError):
            ai.Client(post=FakePost("no json here")).ask_json("x")


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, content_type: str) -> None:
        super().__init__(body)
        self.headers = {"Content-Type": content_type}


class StreamTests(unittest.TestCase):
    def post_with(self, body: bytes, content_type: str = "text/event-stream") -> bytes:
        from unittest import mock
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(body, content_type)) as op:
            out = ai._post("https://h/v1/chat/completions", {"model": "m"}, {}, 30.0)
        sent = json.loads(op.call_args.args[0].data)
        self.assertTrue(sent["stream"])
        return out

    def test_stream_is_joined_into_one_reply(self) -> None:
        body = (b": PROCESSING\n\n"
                b'data: {"choices":[{"delta":{"role":"assistant","reasoning":"hmm"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"Mogwai, "}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"Low"}}]}\n\n'
                b"data: [DONE]\n\n")
        self.assertEqual(ai._reply_text(self.post_with(body)), "Mogwai, Low")

    def test_plain_json_answer_is_kept(self) -> None:
        body = json.dumps({"choices": [{"message": {"content": "hi"}}]}).encode()
        self.assertEqual(ai._reply_text(self.post_with(body, "application/json")), "hi")

    def test_error_inside_stream_is_an_http_error(self) -> None:
        body = b'data: {"error":{"code":429,"message":"rate limit"}}\n\n'
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post_with(body)
        self.assertEqual(caught.exception.code, 429)


class SettingsTests(unittest.TestCase):
    def test_config_round_trip_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            cfg = Config.load(path)
            self.assertEqual(cfg.ai_endpoint, ai.DEFAULT_ENDPOINT)
            cfg.ai_endpoint, cfg.ai_model, cfg.ai_api_key = "http://lan:11434/v1", "llama3", "secret"
            cfg.save()
            again = Config.load(path)
            self.assertEqual((again.ai_endpoint, again.ai_model, again.ai_api_key),
                             ("http://lan:11434/v1", "llama3", "secret"))
            public = again.to_public_dict()
            self.assertNotIn("ai_api_key", public)
            self.assertEqual(public["ai_default_endpoint"], ai.DEFAULT_ENDPOINT)

    def test_set_config_validates_and_blank_resets(self) -> None:
        class Manager:
            def __init__(self) -> None:
                self.cfg = Config()

            def set_config(self, **kw: Any) -> dict[str, Any]:
                # DownloadManager.set_config's check, without the card write.
                if kw.get("ai_endpoint") is not None:
                    self.cfg.ai_endpoint = ai.check_endpoint(kw["ai_endpoint"] or ai.DEFAULT_ENDPOINT)
                return self.cfg.to_public_dict()

        m = Manager()
        bad = ipc.handle_command(m, {"cmd": "set_config", "ai_endpoint": "not a url"})  # type: ignore[arg-type]
        self.assertFalse(bad["ok"])
        ok = ipc.handle_command(m, {"cmd": "set_config", "ai_endpoint": ""})  # type: ignore[arg-type]
        self.assertEqual(ok["config"]["ai_endpoint"], ai.DEFAULT_ENDPOINT)


class ChatRouteTests(unittest.TestCase):
    def test_chat_route_uses_configured_client_under_lease(self) -> None:
        from y2_dlp.web_ui import Api

        leases: list[str] = []

        class Lease:
            def __enter__(self) -> None:
                leases.append("in")

            def __exit__(self, *a: Any) -> None:
                leases.append("out")

        class Manager:
            cfg = Config()

        post = FakePost("Rock")
        api = Api(Manager(), library=object(), lease_fn=Lease,  # type: ignore[arg-type]
                  ai_client=lambda cfg: ai.Client.from_config(cfg, post=post))
        r = api.post("/api/chat", {"messages": [{"role": "user", "content": "genre?"}]})
        self.assertEqual(r, {"ok": True, "reply": "Rock", "model": "kilo-auto/free"})
        self.assertEqual(leases, ["in", "out"])
        sent = post.calls[0][1]["messages"]
        self.assertEqual([m["role"] for m in sent], ["system", "user"])
        self.assertFalse(api.post("/api/chat", {"messages": []})["ok"])


if __name__ == "__main__":
    unittest.main()
