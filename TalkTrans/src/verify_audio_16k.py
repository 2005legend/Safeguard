from pathlib import Path

try:
    import soundfile as sf
except ImportError:
    print("The 'soundfile' package is required. Install project dependencies first.")
    raise SystemExit(1)


TARGET_SAMPLE_RATE = 16_000
TARGET_CHANNELS = 1
AUDIO_DIRECTORY = Path(__file__).resolve().parent.parent / "audio_16k"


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

    for wav_file in wav_files:
        try:
            info = sf.info(str(wav_file))
        except (OSError, RuntimeError) as error:
            print(f"{wav_file.name}: WARNING: could not read file ({error})")
            continue

        print(
            f"{wav_file.name}: "
            f"sample rate={info.samplerate} Hz, "
            f"channels={info.channels}, "
            f"duration={info.duration:.2f} seconds"
        )

        if info.samplerate == TARGET_SAMPLE_RATE and info.channels == TARGET_CHANNELS:
            print("  SUCCESS: file is 16,000 Hz and mono.")
        else:
            print(
                "  WARNING: expected 16,000 Hz and mono "
                f"(found {info.samplerate} Hz and {info.channels} channel(s))."
            )


if __name__ == "__main__":
    main()
