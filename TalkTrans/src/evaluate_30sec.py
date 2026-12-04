import re
import sys
import unicodedata
from pathlib import Path

import jiwer


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_FILE = PROJECT_ROOT / "dataset" / "reference_30sec_codemix.txt"
SARVAM_FILE = PROJECT_ROOT / "results" / "sarvam_tanglish_30sec_codemix.txt"

WORD_TRANSFORM = jiwer.Compose([jiwer.ReduceToListOfListOfWords()])
CHARACTER_TRANSFORM = jiwer.Compose([jiwer.ReduceToListOfListOfChars()])


def read_transcript(path, label):
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"{label} file not found: {path}")
    except (OSError, UnicodeError) as error:
        print(f"Could not read the {label} file ({type(error).__name__}): {path}")
    return None


def normalize_text(text):
    # Replace punctuation with spaces so word boundaries remain intact.
    without_punctuation = "".join(
        " " if unicodedata.category(character).startswith("P") else character
        for character in text
    )
    return re.sub(r"\s+", " ", without_punctuation).strip()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    reference = read_transcript(REFERENCE_FILE, "reference transcript")
    sarvam_transcript = read_transcript(SARVAM_FILE, "Sarvam transcript")

    print("Reference transcript:")
    print(reference if reference is not None and reference.strip() else "<empty>")
    print("\nSarvam transcript:")
    print(
        sarvam_transcript
        if sarvam_transcript is not None and sarvam_transcript.strip()
        else "<empty>"
    )

    if reference is None or sarvam_transcript is None:
        print("\nWER: N/A")
        print("CER: N/A")
        return

    normalized_reference = normalize_text(reference)
    normalized_sarvam = normalize_text(sarvam_transcript)

    if not normalized_reference or not normalized_sarvam:
        print("\nWER: N/A (reference or Sarvam transcript is empty)")
        print("CER: N/A (reference or Sarvam transcript is empty)")
        return

    try:
        word_error_rate = jiwer.wer(
            normalized_reference,
            normalized_sarvam,
            reference_transform=WORD_TRANSFORM,
            hypothesis_transform=WORD_TRANSFORM,
        )
        character_error_rate = jiwer.cer(
            normalized_reference,
            normalized_sarvam,
            reference_transform=CHARACTER_TRANSFORM,
            hypothesis_transform=CHARACTER_TRANSFORM,
        )
    except (TypeError, ValueError) as error:
        print(f"\nCould not calculate metrics ({type(error).__name__}).")
        print("WER: N/A")
        print("CER: N/A")
        return

    print(f"\nWER: {word_error_rate:.2%}")
    print(f"CER: {character_error_rate:.2%}")
    print(
        "\nNote: These are approximate text-matching metrics; "
        "Tamil-English code-mixed spelling can vary."
    )


if __name__ == "__main__":
    main()
