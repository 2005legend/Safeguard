from math import gcd
from pathlib import Path

try:
    import soundfile as sf
    from scipy.signal import resample_poly
except ImportError as error:
    print(
        f"Required package '{error.name}' is unavailable. "
        "Install the project dependencies first."
    )
    raise SystemExit(1)


TARGET_SAMPLE_RATE = 16_000
PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_FILE = PROJECT_ROOT / "audio" / "tanglish_30sec.wav"
OUTPUT_FILE = PROJECT_ROOT / "audio_16k" / "tanglish_30sec.wav"


def main():
    if not INPUT_FILE.is_file():
        print(f"Input audio file not found: {INPUT_FILE}")
        return

    try:
        # Read all channels so they can be combined into one mono channel.
        audio, original_sample_rate = sf.read(
            str(INPUT_FILE), dtype="float32", always_2d=True
        )
        if original_sample_rate <= 0:
            raise ValueError("the file has an invalid sample rate")
        if audio.shape[0] == 0:
            raise ValueError("the file contains no audio samples")

        # Average multiple channels to create mono audio.
        mono_audio = audio.mean(axis=1)

        # Resample using a reduced ratio for efficient polyphase conversion.
        divisor = gcd(original_sample_rate, TARGET_SAMPLE_RATE)
        converted_audio = resample_poly(
            mono_audio,
            TARGET_SAMPLE_RATE // divisor,
            original_sample_rate // divisor,
        )

        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        sf.write(
            str(OUTPUT_FILE),
            converted_audio,
            TARGET_SAMPLE_RATE,
            subtype="PCM_16",
        )

        # Read the saved file's metadata to report its actual output properties.
        output_info = sf.info(str(OUTPUT_FILE))
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Could not convert {INPUT_FILE.name}: {error}")
        return

    print(
        f"Saved {OUTPUT_FILE.relative_to(PROJECT_ROOT)}: "
        f"duration={output_info.duration:.2f} seconds, "
        f"sample rate={output_info.samplerate} Hz, "
        f"channels={output_info.channels}"
    )


if __name__ == "__main__":
    main()
