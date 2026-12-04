import re
from pathlib import Path

import jiwer
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVALUATION_FILE = PROJECT_ROOT / "results" / "sarvam_evaluation.csv"
REQUIRED_COLUMNS = {
    "audio_file",
    "reference_tamil_script",
    "sarvam_output",
    "meaning_preserved",
}

# Use only whitespace normalization; keep punctuation, case, and script intact.
WORD_TRANSFORM = jiwer.Compose([jiwer.ReduceToListOfListOfWords()])
CHARACTER_TRANSFORM = jiwer.Compose([jiwer.ReduceToListOfListOfChars()])


def normalize_text(value):
    """Collapse whitespace and return None for missing or blank cells."""
    if pd.isna(value):
        return None

    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def calculate_metrics(reference, hypothesis):
    word_error_rate = jiwer.wer(
        reference,
        hypothesis,
        reference_transform=WORD_TRANSFORM,
        hypothesis_transform=WORD_TRANSFORM,
    )
    character_error_rate = jiwer.cer(
        reference,
        hypothesis,
        reference_transform=CHARACTER_TRANSFORM,
        hypothesis_transform=CHARACTER_TRANSFORM,
    )
    return word_error_rate, character_error_rate


def main():
    try:
        evaluation_data = pd.read_csv(EVALUATION_FILE)
    except (
        OSError,
        UnicodeDecodeError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ) as error:
        print(
            f"Could not read {EVALUATION_FILE} "
            f"({type(error).__name__}). Check that the CSV exists and is valid."
        )
        return

    missing_columns = REQUIRED_COLUMNS.difference(evaluation_data.columns)
    if missing_columns:
        print(
            "The evaluation CSV is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )
        return

    valid_pairs = []

    for row_number, row in evaluation_data.iterrows():
        audio_file = normalize_text(row["audio_file"])
        if audio_file is None:
            audio_file = f"row {row_number + 1}"

        reference = normalize_text(row["reference_tamil_script"])
        hypothesis = normalize_text(row["sarvam_output"])
        manual_label = normalize_text(row["meaning_preserved"])
        if manual_label is None:
            manual_label = "Missing"

        print(f"\n{audio_file}")
        print(f"  Manual meaning_preserved: {manual_label}")

        if reference is None or hypothesis is None:
            missing_text = []
            if reference is None:
                missing_text.append("reference_tamil_script")
            if hypothesis is None:
                missing_text.append("sarvam_output")
            print("  WER: N/A")
            print("  CER: N/A")
            print(f"  Skipped metrics: empty or missing {', '.join(missing_text)}.")
            continue

        try:
            word_error_rate, character_error_rate = calculate_metrics(
                reference, hypothesis
            )
        except (TypeError, ValueError) as error:
            print("  WER: N/A")
            print("  CER: N/A")
            print(f"  Skipped metrics ({type(error).__name__}).")
            continue

        print(f"  WER: {word_error_rate:.2%}")
        print(f"  CER: {character_error_rate:.2%}")
        valid_pairs.append((reference, hypothesis))

    print("\nOverall")
    if not valid_pairs:
        print("  WER: N/A (no rows with both reference and output text)")
        print("  CER: N/A (no rows with both reference and output text)")
        return

    # Combine valid rows to calculate corpus-level, rather than averaged, rates.
    overall_reference = " ".join(reference for reference, _ in valid_pairs)
    overall_hypothesis = " ".join(hypothesis for _, hypothesis in valid_pairs)

    try:
        overall_wer, overall_cer = calculate_metrics(
            overall_reference, overall_hypothesis
        )
    except (TypeError, ValueError) as error:
        print(f"  WER: N/A ({type(error).__name__})")
        print(f"  CER: N/A ({type(error).__name__})")
        return

    print(f"  WER: {overall_wer:.2%} ({len(valid_pairs)} valid recordings)")
    print(f"  CER: {overall_cer:.2%} ({len(valid_pairs)} valid recordings)")


if __name__ == "__main__":
    main()
