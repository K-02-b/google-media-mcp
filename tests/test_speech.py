"""No provider credentials or network required."""

import base64
import io
import os
import wave
from contextlib import contextmanager
from unittest.mock import Mock

import httpx
import pytest

from google_media_mcp import config, speech


@pytest.fixture
def wav(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE", tmp_path)
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "output")
    for attr in ("KEY", "FAL_KEY"):
        key = tmp_path / attr
        key.write_text("offline")
        key.chmod(0o600)
        monkeypatch.setattr(speech, attr, key)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", ""))
        audio.writeframes(b"\x01\x00" * 24000)
    return buf.getvalue()


@pytest.mark.parametrize(
    "error",
    [
        {"code": "rate_limit_exceeded"},
        {"code": "quota_exceeded"},
        {
            "code": "too_many_requests",
            "message": "Rate limit exceeded for model gemini-3.8-flash-tts (limit: 10 requests per day on Free Tier).",
        },
        {"status": "RESOURCE_EXHAUSTED", "code": 429},
    ],
)
def test_google_first_every_time(wav, monkeypatch, error):
    quota = httpx.Response(429, json={"error": error})
    cdn = httpx.Response(200, json={"audio": {"url": "https://v3b.fal.media/files/example.wav"}})
    block = {"type": "audio", "data": base64.b64encode(wav).decode()}
    google = httpx.Response(200, json={"steps": [{"type": "model_output", "content": [block]}]})
    http = Mock(side_effect=[quota, cdn, google])
    monkeypatch.setattr(httpx, "post", http)

    @contextmanager
    def download(method, url, **kwargs):
        assert method == "GET" and url.host == "v3b.fal.media"
        assert "headers" not in kwargs and not kwargs["follow_redirects"]
        yield httpx.Response(200, content=wav)

    monkeypatch.setattr(httpx, "stream", download)
    result = speech.tts("你好", "自然", "Kore", "语音示例.wav", allow_paid_fallback=True)
    assert result["path"] == str(config.OUTPUT / "语音示例.wav")
    assert (config.OUTPUT / "语音示例.wav").read_bytes() == wav
    assert result["provider"] == "fal.ai" and result["estimated_usd"] == 0.00009
    assert result["seconds"] == 1
    assert http.call_args.kwargs["json"] == dict(
        voice="Kore", style_instructions="自然", prompt="你好"
    )
    assert http.call_args.args[0] == speech.FAL_URL
    assert "x-goog-api-key" not in http.call_args.kwargs["headers"]
    target = config.BASE / "自选目录" / "Google 旁白.wav"
    assert speech.tts("你好", output_path=str(target))["provider"] == "google"
    assert target.read_bytes() == wav
    assert http.call_count == 3 and "googleapis.com" in http.call_args.args[0]
    assert http.call_args.kwargs["json"]["generation_config"]["speech_config"] == [
        {"voice": "Charon"}
    ]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, text="proxy"),
        httpx.Response(429, json={"error": {"code": "safety"}}),
        httpx.Response(200, json={"steps": []}),
        httpx.ReadTimeout("timeout"),
        *[
            httpx.Response(n, json={"error": {"code": "quota_exceeded"}})
            for n in (400, 401, 402, 403, 500, 503)
        ],
    ],
)
def test_no_paid_retry(wav, monkeypatch, response):
    http = Mock(side_effect=[response])
    monkeypatch.setattr(httpx, "post", http)
    with pytest.raises(ValueError):
        speech.tts("你好", allow_paid_fallback=True)
    assert http.call_count == 1


@pytest.mark.parametrize("state", ["missing", "permissions", "invalid_url", "timeout", "failed"])
def test_fal_guardrails(wav, monkeypatch, state):
    if state == "missing":
        speech.FAL_KEY.unlink()
    if state == "permissions":
        if os.name == "nt":
            pytest.skip("Windows uses directory ACLs, not POSIX mode bits")
        speech.FAL_KEY.chmod(0o644)
    outcome = {"timeout": httpx.ReadTimeout("timeout"), "failed": httpx.Response(503)}.get(
        state, httpx.Response(200, json={"audio": {"url": "https://other.example/files/test.wav"}})
    )
    http = Mock(
        side_effect=[httpx.Response(429, json={"error": {"code": "too_many_requests"}}), outcome]
    )
    monkeypatch.setattr(httpx, "post", http)
    monkeypatch.setattr(httpx, "stream", Mock(side_effect=AssertionError("unexpected download")))
    with pytest.raises(ValueError):
        speech.tts("你好", allow_paid_fallback=True)
    assert http.call_count == (1 if state in ("missing", "permissions") else 2)


def test_confirmed_quota_does_not_authorize_fal(wav, monkeypatch):
    http = Mock(return_value=httpx.Response(429, json={"error": {"code": "quota_exceeded"}}))
    monkeypatch.setattr(httpx, "post", http)
    for args in ({}, {"allow_paid_fallback": False}):
        with pytest.raises(ValueError, match="未授权"):
            speech.tts("你好", **args)
    assert http.call_count == 2 and all(
        "googleapis.com" in call.args[0] for call in http.call_args_list
    )
