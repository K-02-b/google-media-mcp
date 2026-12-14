"""Each call starts with Google. Only explicit quota errors allow paid fallback."""

import base64
import io
import wave

import httpx

from .config import FAL_KEY, FAL_URL, KEY, PROXY, TTS, configured
from .paths import destination, save

LIMIT_CODES = {"rate_limit_exceeded", "quota_exceeded", "too_many_requests"}


def fal_configured():
    return configured(FAL_KEY)


def limit_reason(response):
    # https://aistudio.google.com/docs/api-errors — non-streaming Interactions API
    if response.status_code != 429:
        return None
    try:
        err = response.json()["error"]
    except (ValueError, TypeError, KeyError):
        return None
    if not isinstance(err, dict):
        return None
    code = err.get("code")
    if isinstance(code, str) and code in LIMIT_CODES:
        return code
    if code in (429, "429", None) and err.get("status") == "RESOURCE_EXHAUSTED":
        return "RESOURCE_EXHAUSTED"
    return None


def fal_tts(text, style, voice, reason, output_path=None):
    if not fal_configured():
        raise ValueError(f"Google 超限 ({reason})，未配置可用的 fal.ai 密钥，未发送付费请求。")
    key = FAL_KEY.read_text(encoding="utf-8-sig").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("fal.ai 密钥格式错误，未发送请求。")
    destination(output_path, "tts")
    body = {"prompt": text, "voice": voice}
    if style.strip():
        body["style_instructions"] = style
    try:
        response = httpx.post(
            FAL_URL,
            json=body,
            proxy=PROXY,
            trust_env=False,
            timeout=120,
            follow_redirects=False,
            headers={"Authorization": "Key " + key, "X-Fal-No-Retry": "1"},
        )
        if response.status_code != 200:
            raise ValueError(
                f"Google 超限 ({reason})，fal.ai 返回 HTTP {response.status_code}，未重试。"
            )
        try:
            url = httpx.URL(response.json()["audio"]["url"])
        except (TypeError, KeyError, ValueError, httpx.InvalidURL):
            raise ValueError("fal.ai 返回中无有效音频链接，可能已计费，未重试。") from None
        if (
            url.scheme != "https"
            or url.userinfo
            or url.port not in (None, 443)
            or not (url.host == "fal.media" or url.host.endswith(".fal.media"))
        ):
            raise ValueError("fal.ai 音频链接不符合预期，未下载，可能已计费。")
        # Never send the API authorization header to file storage.
        with httpx.stream(
            "GET", url, proxy=PROXY, trust_env=False, timeout=45, follow_redirects=False
        ) as download:
            if download.status_code != 200:
                raise ValueError("fal.ai 已返回结果，但音频下载失败，请勿重复提交。")
            audio = bytearray()
            for block in download.iter_bytes():
                audio.extend(block)
                if len(audio) > 80 * 1024**2:
                    raise ValueError("fal.ai 文件过大，已停止下载。")
    except httpx.HTTPError:
        raise ValueError("fal.ai 连接异常，可能已计费，请检查请求记录。未自动重试。") from None
    result = save_voice(bytes(audio), voice, "fal.ai", output_path)
    result.update(
        google_limit=reason, characters=len(text), estimated_usd=round(len(text) * 0.045 / 1000, 6)
    )
    return result


def tts(
    text: str,
    style: str = "",
    voice: str = "Charon",
    output_path: str | None = None,
    allow_paid_fallback: bool = False,
) -> dict:
    """Render a WAV with the chosen Gemini voice and optional style."""
    if type(allow_paid_fallback) is not bool:
        raise ValueError("allow_paid_fallback 必须为布尔值。")
    if not text.strip() or len(text) > 4000 or len(style) > 300:
        raise ValueError("请输入 1 到 4000 字，风格描述最长 300 字。")
    destination(output_path, "tts")
    if not configured(KEY):
        raise ValueError("语音未启用。请配置 Google AI Studio 专用密钥并自行确认结算档位。")
    key = KEY.read_text(encoding="utf-8-sig").strip()
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError("语音专用密钥无效。")
    part = {"type": "text", "text": text}
    if style.strip():
        part["annotations"] = [{"type": "speech_metadata", "style": style}]
    payload = {
        "model": TTS,
        "store": False,
        "input": [{"type": "user_input", "content": [part]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    try:
        res = httpx.post(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            json=payload,
            headers={"x-goog-api-key": key},
            proxy=PROXY,
            trust_env=False,
            timeout=120,
            follow_redirects=False,
        )
    except httpx.HTTPError:
        raise ValueError("Google TTS 连接失败，未重试。") from None
    reason = limit_reason(res)
    if reason:
        if not allow_paid_fallback:
            raise ValueError(f"Google 超限 ({reason})；本次未授权 fal.ai 回退，未发送 fal 请求。")
        return fal_tts(text, style, voice, reason, output_path)
    if res.status_code != 200:
        raise ValueError(f"Google TTS 返回 HTTP {res.status_code}，已停止。")
    blocks = [
        b
        for step in res.json().get("steps", [])
        if step.get("type") == "model_output"
        for b in step.get("content", [])
        if b.get("type") == "audio" and b.get("data")
    ]
    if not blocks:
        raise ValueError("Google 未返回音频。")
    return save_voice(
        base64.b64decode(blocks[-1]["data"], validate=True), voice, "google", output_path
    )


def save_voice(audio, voice, provider, output_path=None):
    with wave.open(io.BytesIO(audio), "rb") as f:
        if (
            not f.getnframes()
            or len(f.readframes(f.getnframes()))
            != f.getnframes() * f.getnchannels() * f.getsampwidth()
        ):
            raise ValueError("音频不完整。")
        duration = f.getnframes() / f.getframerate()
    return {
        "path": save(audio, "wav", voice.lower(), output_path),
        "seconds": round(duration, 2),
        "voice": voice,
        "model": TTS,
        "provider": provider,
    }
