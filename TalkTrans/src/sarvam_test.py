import os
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
INPUT_DIRECTORY = PROJECT_ROOT / "audio_16k"
RESULTS_DIRECTORY = PROJECT_ROOT / "results"


def main():
    # Load secrets from the .env file in the project root.
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("SARVAM_API_KEY")

    if not api_key or not api_key.strip():
        print(
            "SARVAM_API_KEY is missing. Add it to the project's .env file "
            "and try again."
        )
        return

    try:
        client = SarvamAI(api_subscription_key=api_key.strip())
    except (TypeError, ValueError):
        print("Could not initialize the Sarvam client. Check the SDK setup.")
        return

    try:
        RESULTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"Could not create the results folder ({type(error).__name__}).")
        return

    for recording_number in range(1, 6):
        audio_filename = f"tanglish_{recording_number:03d}.wav"
        audio_file_path = INPUT_DIRECTORY / audio_filename
        transcript_path = (
            RESULTS_DIRECTORY
            / f"sarvam_tanglish_{recording_number:03d}_codemix.txt"
        )

        if not audio_file_path.is_file():
            print(f"{audio_filename}: audio file not found; skipping.")
            continue

        try:
            # Open each recording in binary mode, as required by the SDK.
            with audio_file_path.open("rb") as audio_file:
                response = client.speech_to_text.transcribe(
                    file=audio_file,
                    model="saaras:v4",
                    mode="codemix",
                )
        except ApiError as error:
            print(
                f"{audio_filename}: Sarvam API request failed "
                f"(HTTP {error.status_code}); skipping this file."
            )
            continue
        except HTTPError as error:
            print(
                f"{audio_filename}: connection failed "
                f"({type(error).__name__}); skipping this file."
            )
            continue
        except TypeError:
            print(
                f"{audio_filename}: installed Sarvam SDK rejected the request "
                "parameters; skipping this file."
            )
            continue
        except (OSError, ValueError) as error:
            print(
                f"{audio_filename}: could not read or process the file "
                f"({type(error).__name__}); skipping this file."
            )
            continue

        try:
            transcript = response.transcript
        except AttributeError:
            print(
                f"{audio_filename}: Sarvam returned no transcript field; "
                "skipping this file."
            )
            continue

        print(f"{audio_filename}: {transcript}")

        try:
            transcript_path.write_text(transcript, encoding="utf-8")
        except OSError as error:
            print(
                f"{audio_filename}: transcript could not be saved "
                f"({type(error).__name__})."
            )
            continue

        print(f"Saved transcript to {transcript_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
