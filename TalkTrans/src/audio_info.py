from pathlib import Path

try:
    import soundfile as sf
except ImportError:
    print("The 'soundfile' package is required. Install project dependencies first.")
    raise SystemExit(1)


def main():
    audio_dir = Path(__file__).resolve().parent.parent / "audio"

    if not audio_dir.is_dir():
        print(f"Audio folder not found: {audio_dir}")
        return

    audio_files = sorted(path for path in audio_dir.iterdir() if path.is_file())
    if not audio_files:
        print(f"No audio files found in: {audio_dir}")
        return

    for audio_file in audio_files:
        try:
            info = sf.info(str(audio_file))
        except (OSError, RuntimeError) as error:
            print(f"{audio_file.name}: could not read audio file ({error})")
            continue

        print(
            f"{audio_file.name}: "
            f"duration={info.duration:.2f} seconds, "
            f"sample rate={info.samplerate} Hz, "
            f"channels={info.channels}"
        )


if __name__ == "__main__":
    main()
