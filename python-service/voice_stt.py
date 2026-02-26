"""
Whisper STT — Server-side speech-to-text via Groq's Whisper endpoint.

Reuses GROQ_API_KEY (no extra API key needed).
Accepts raw audio bytes (webm/wav), returns transcript.
"""

import io
import httpx
from config import GROQ_API_KEY, WHISPER_MODEL


GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def transcribe(audio_bytes: bytes, filename: str = "recording.webm") -> dict:
    """
    Transcribe audio bytes using Groq's Whisper API.

    Returns:
        {
            "transcript": str,
            "language": str | None,
            "success": True
        }
    Or on failure:
        {
            "transcript": "",
            "error": str,
            "success": False
        }
    """
    if not GROQ_API_KEY:
        return {"transcript": "", "error": "GROQ_API_KEY not set", "success": False}

    try:
        # Groq uses OpenAI-compatible multipart form
        files = {
            "file": (filename, io.BytesIO(audio_bytes), "audio/webm"),
        }
        data = {
            "model": WHISPER_MODEL,
            "language": "en",
            "response_format": "json",
        }
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
        }

        resp = httpx.post(
            GROQ_STT_URL,
            files=files,
            data=data,
            headers=headers,
            timeout=30.0,
        )

        if resp.status_code != 200:
            return {
                "transcript": "",
                "error": f"Whisper API error {resp.status_code}: {resp.text[:200]}",
                "success": False,
            }

        result = resp.json()
        return {
            "transcript": result.get("text", "").strip(),
            "language": result.get("language", "en"),
            "success": True,
        }

    except Exception as e:
        return {
            "transcript": "",
            "error": f"STT failed: {str(e)}",
            "success": False,
        }
