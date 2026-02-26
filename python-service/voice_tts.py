"""
ElevenLabs TTS — Server-side text-to-speech.

Returns raw mp3 audio bytes that can be streamed to the browser.
"""

import httpx
from config import ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID, ELEVENLABS_MODEL


def synthesize(text: str) -> dict:
    """
    Convert text to speech via ElevenLabs API.

    Returns:
        {
            "audio": bytes (mp3),
            "success": True
        }
    Or on failure:
        {
            "audio": b"",
            "error": str,
            "success": False
        }
    """
    if not ELEVENLABS_API_KEY:
        return {"audio": b"", "error": "ELEVENLABS_API_KEY not set", "success": False}

    if not text or not text.strip():
        return {"audio": b"", "error": "Empty text", "success": False}

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"

    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }

    payload = {
        "text": text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {
            "stability": 0.6,        # Slightly varied = more natural
            "similarity_boost": 0.8,  # Stay close to voice profile
            "style": 0.3,            # Mild expressiveness (teacher-like)
            "use_speaker_boost": True,
        },
    }

    try:
        resp = httpx.post(url, json=payload, headers=headers, timeout=30.0)

        if resp.status_code != 200:
            return {
                "audio": b"",
                "error": f"ElevenLabs error {resp.status_code}: {resp.text[:200]}",
                "success": False,
            }

        return {
            "audio": resp.content,
            "success": True,
        }

    except Exception as e:
        return {
            "audio": b"",
            "error": f"TTS failed: {str(e)}",
            "success": False,
        }
