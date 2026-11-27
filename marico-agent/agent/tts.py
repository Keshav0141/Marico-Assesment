"""Cloud text-to-speech via Gemini's TTS models (works on the free API key).

Used when the caller's device has no voice for the call language (common for Hindi, Tamil, etc.
on stock Windows/Chrome). Calls the REST API with httpx (already installed with the openai SDK)
so no extra dependency is needed. Returns WAV bytes.
"""
from __future__ import annotations

import base64
import os
import struct
from collections import OrderedDict

import httpx

MODELS = [m.strip() for m in os.environ.get(
    "TTS_MODELS", "gemini-3.8-flash-tts,gemini-3.1-flash-tts-preview,gemini-2.5-flash-preview-tts").split(",") if m.strip()]
VOICE = os.environ.get("TTS_VOICE", "Kore")  # a warm female voice for "Asha"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_CACHE: OrderedDict[str, bytes] = OrderedDict()


def _wav(pcm: bytes, rate: int = 24000, channels: int = 1, bits: int = 16) -> bytes:
    byte_rate = rate * channels * bits // 8
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack(
        "<IHHIIHH", 16, 1, channels, rate, byte_rate, channels * bits // 8, bits) + b"data" + struct.pack("<I", len(pcm))
    return header + pcm


def synthesize(text: str, voice: str | None = None) -> bytes:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    text = text.strip()[:700]
    voice = voice or VOICE
    ck = voice + "|" + text
    if ck in _CACHE:
        return _CACHE[ck]
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    last = None
    for model in MODELS:  # fall through to the next model when one is out of free quota
        try:
            r = httpx.post(URL.format(model=model), json=body, headers={"x-goog-api-key": key}, timeout=40)
            if r.status_code != 200:
                last = f"{model}: HTTP {r.status_code}"
                continue
            part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
            data, mime = base64.b64decode(part["data"]), part.get("mimeType", "").lower()
            if "wav" not in mime:  # raw 16-bit PCM ("audio/L16; rate=24000")
                rate = 24000
                for bit in mime.split(";"):
                    if bit.strip().startswith("rate="):
                        rate = int(bit.split("=")[1])
                data = _wav(data, rate)
            _CACHE[ck] = data
            if len(_CACHE) > 200:
                _CACHE.popitem(last=False)
            return data
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            last = f"{model}: {type(e).__name__}"
    raise RuntimeError(f"no TTS model available ({last})")
