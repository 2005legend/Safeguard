import os
import time
from pathlib import Path

try:
    from dotenv import load_dotenv
    from httpx import HTTPError
    from sarvamai import SarvamAI
    from sarvamai.core.api_error import ApiError
except ImportError as error:
    print(
        f"Required package '{error.name}' is unavailable. "
        "Install the project dependencies first."
    )
    raise SystemExit(1)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
AUDIO_FILE = PROJECT_ROOT / "audio_16k" / "tanglish_30sec.wav"
TRANSCRIPT_FILE = PROJECT_ROOT / "results" / "sarvam_tanglish_30sec_codemix.txt"
KEYTERMS = ["Python", "AI", "speech recognition", "Sarvam API", "assistant"]


def main():
    # Load the API key from the .env file in the project root.
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("SARVAM_API_KEY")

    if not api_key or not api_key.strip():
        print(
            "SARVAM_API_KEY is missing. Add it to the project's .env file "
            "and try again."
        )
        return

    if not AUDIO_FILE.is_file():
        print(f"Audio file not found: {AUDIO_FILE}")
        return

    try:
        client = SarvamAI(api_subscription_key=api_key.strip())
    except (TypeError, ValueError):
        print("Could not initialize the Sarvam client. Check the SDK setup.")
        return

    try:
        with AUDIO_FILE.open("rb") as audio_file:
            request_started_at = time.perf_counter()
            response = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="codemix",
                keyterms=KEYTERMS,
            )
            response_time = time.perf_counter() - request_started_at
    except ApiError as error:
        print(
            f"Sarvam API request failed (HTTP {error.status_code}). "
            "Check the API key, account limits, and audio file."
        )
        return
    except HTTPError as error:
        print(
            f"Could not connect to Sarvam ({type(error).__name__}). "
            "Check your internet connection and try again."
        )
        return
    except TypeError:
        print(
            "The installed Sarvam SDK rejected the transcription parameters. "
            "Check that the current sarvamai package is installed."
        )
        return
    except (OSError, ValueError) as error:
        print(
            f"Could not read or process the audio "
            f"({type(error).__name__}). Check the file and try again."
        )
        return

    try:
        transcript = response.transcript
    except AttributeError:
        print("Sarvam returned a response without a transcript.")
        return

    print("Transcription:")
    print(transcript)
    print(f"API response time: {response_time:.2f} seconds")

    try:
        TRANSCRIPT_FILE.parent.mkdir(parents=True, exist_ok=True)
        TRANSCRIPT_FILE.write_text(transcript, encoding="utf-8")
    except OSError as error:
        print(
            f"Transcription was returned but could not be saved "
            f"({type(error).__name__})."
        )
        return

    print(f"Transcript saved to {TRANSCRIPT_FILE.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
