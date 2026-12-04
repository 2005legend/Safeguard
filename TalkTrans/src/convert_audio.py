from math import gcd
from pathlib import Path

try:
    import soundfile as sf
    from scipy.signal import resample_poly
except ImportError:
    print(
        "Audio conversion requires 'soundfile' and 'scipy'. "
        "Install the project dependencies first."
    )
    raise SystemExit(1)


TARGET_SAMPLE_RATE = 16_000
PROJECT_ROOT = Path(__file__).resolve().parent.parent
AUDIO_DIRECTORY = PROJECT_ROOT / "audio"
OUTPUT_DIRECTORY = PROJECT_ROOT / "audio_16k"


def main():
    if not AUDIO_DIRECTORY.is_dir():
        print(f"Audio folder not found: {AUDIO_DIRECTORY}")
        return

    wav_files = sorted(
        path
        for path in AUDIO_DIRECTORY.iterdir()
        if path.is_file() and path.suffix.lower() == ".wav"
    )
    if not wav_files:
        print(f"No WAV files found in: {AUDIO_DIRECTORY}")
        return

    try:
        # Create a separate destination so the original recordings stay unchanged.
        OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"Could not create output folder: {error}")
        return

    for wav_file in wav_files:
        try:
            # Keep channels as a second dimension, even for mono input.
            audio, original_sample_rate = sf.read(
                str(wav_file), dtype="float32", always_2d=True
            )
            if original_sample_rate <= 0:
                raise ValueError("the file has an invalid sample rate")

            original_channels = audio.shape[1]

            # Average the channels to produce one mono channel.
            mono_audio = audio.mean(axis=1)

            # Resample only when necessary; reduce the ratio for efficiency.
            if original_sample_rate != TARGET_SAMPLE_RATE:
                divisor = gcd(original_sample_rate, TARGET_SAMPLE_RATE)
                mono_audio = resample_poly(
                    mono_audio,
                    TARGET_SAMPLE_RATE // divisor,
                    original_sample_rate // divisor,
                )

            output_path = OUTPUT_DIRECTORY / wav_file.name
            sf.write(
                str(output_path),
                mono_audio,
                TARGET_SAMPLE_RATE,
                subtype="PCM_16",
            )
        except (OSError, RuntimeError, ValueError) as error:
            print(f"{wav_file.name}: could not convert file ({error})")
            continue

        print(
            f"{wav_file.name}: "
            f"sample rate {original_sample_rate} -> {TARGET_SAMPLE_RATE} Hz, "
            f"channels {original_channels} -> 1"
        )


if __name__ == "__main__":
    main()
