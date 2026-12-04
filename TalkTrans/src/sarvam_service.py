
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError
from httpx import HTTPError

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


def transcribe_audio(audio_file_path):
    """
    Transcribe audio into:
    1. Tamil-English mixed-script text
    2. English translation
    """

    api_key = os.getenv("SARVAM_API_KEY")

    if not api_key or not api_key.strip():
        raise ValueError("Sarvam API key is missing from .env.")

    client = SarvamAI(
        api_subscription_key=api_key.strip()
    )

    results = {
        "codemix": None,
        "english": None,
        "response_time": None,
        "error": None
    }

    start_time = time.perf_counter()

    # First request: Tamil-English mixed-script transcription
    try:
        with open(audio_file_path, "rb") as audio_file:
            response = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="codemix",
                keyterms=[
                    "Python",
                    "AI",
                    "speech recognition",
                    "Sarvam API",
                    "assistant"
                ]
            )

        results["codemix"] = response.transcript

    except (ApiError, HTTPError, OSError, ValueError) as error:
        raise RuntimeError(
            f"Codemix transcription failed: {type(error).__name__}"
        ) from error

    # Second request: English translation
    try:
        with open(audio_file_path, "rb") as audio_file:
            response = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="translate"
            )

        results["english"] = response.transcript

    except (ApiError, HTTPError, OSError, ValueError) as error:
        results["error"] = (
            f"English translation failed: {type(error).__name__}"
        )

    results["response_time"] = round(
        time.perf_counter() - start_time, 2
    )

    return results
