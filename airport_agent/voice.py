from __future__ import annotations

import io
import os

from openai import OpenAI


def transcribe_audio(data: bytes, filename: str = "question.wav", mime_type: str = "audio/wav") -> str:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is required for speech transcription.")
    client = OpenAI()
    buffer = io.BytesIO(data)
    buffer.name = filename
    transcript = client.audio.transcriptions.create(model="gpt-4o-transcribe", file=buffer)
    return transcript.text


def synthesize_summary(text: str, voice: str = "marin") -> bytes:
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is required for text-to-speech.")
    client = OpenAI()
    response = client.audio.speech.create(
        model="gpt-4o-mini-tts",
        voice=voice,
        input=text[:4000],
        instructions="Speak as a concise, professional investment analyst.",
        response_format="mp3",
    )
    return response.read()
