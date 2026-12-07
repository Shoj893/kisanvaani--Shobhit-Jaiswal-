"""Speech-to-Text (STT) and Text-to-Speech (TTS) service abstraction."""
from __future__ import annotations

import base64
import io
import math
import struct
import wave
from typing import Any

import httpx

from services.common.config import OPENAI_API_KEY

LANGUAGE_BCP47 = {
    "hi": "hi-IN",
    "mr": "mr-IN",
    "te": "te-IN",
    "ta": "ta-IN",
    "en": "en-IN",
    "hi-en": "hi-IN",
}


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "query.webm",
    language_hint: str = "hi",
    transcript_fallback: str = "",
) -> dict[str, Any]:
    """Transcribe voice audio via OpenAI Whisper API when configured, else browser/fallback transcript."""
    if OPENAI_API_KEY and audio_bytes:
        try:
            lang_iso = "hi" if language_hint == "hi-en" else language_hint
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                    files={"file": (filename, audio_bytes, "audio/webm")},
                    data={"model": "whisper-1", "language": lang_iso},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    return {
                        "transcript": data.get("text", "").strip(),
                        "engine": "openai-whisper-1",
                        "language": language_hint,
                    }
        except Exception:
            pass

    return {
        "transcript": transcript_fallback.strip(),
        "engine": "web-speech-api-hybrid",
        "language": language_hint,
        "note": "Transcribed via client Web Speech API / low-bandwidth fallback (set OPENAI_API_KEY for server-side Whisper).",
    }


def synthesize_speech_payload(text: str, language: str = "hi") -> dict[str, Any]:
    """Return TTS audio payload (OpenAI TTS mp3 when configured, else Web Speech metadata + confirmation chime)."""
    bcp47 = LANGUAGE_BCP47.get(language, "en-IN")
    if OPENAI_API_KEY and text:
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    "https://api.openai.com/v1/audio/speech",
                    headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                    json={
                        "model": "gpt-4o-mini-tts",
                        "voice": "alloy",
                        "input": text[:1000],
                    },
                )
                if resp.status_code == 200:
                    b64 = base64.b64encode(resp.content).decode("ascii")
                    return {
                        "engine": "openai-gpt-4o-mini-tts",
                        "lang_bcp47": bcp47,
                        "mime_type": "audio/mpeg",
                        "audio_base64": b64,
                        "text": text,
                    }
        except Exception:
            pass

    # Lightweight 180ms confirmation tone WAV fallback for low-bandwidth browsers without TTS voices
    buf = io.BytesIO()
    sample_rate = 8000
    duration = 0.16
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(int(sample_rate * duration)):
            val = int(4500 * math.sin(2 * math.pi * 660 * (i / sample_rate)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))

    return {
        "engine": "web-speech-synthesis",
        "lang_bcp47": bcp47,
        "mime_type": "audio/wav",
        "chime_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
        "text": text,
    }
