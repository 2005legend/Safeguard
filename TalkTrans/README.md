# ADAPTIX AI — Tamil-English ASR experiment

This project will provide a place to compare two speech recognition models on
Tamil-English mixed speech:

- **Sarvam Saaras v4**, accessed through the Sarvam API.
- **Tamil-ASR-Qwen3**, an open-source model.

The experiment is intended to organize audio and dataset files, capture model
transcriptions, and compare their results. It includes audio preparation tools
and a small Sarvam API test; Tamil-ASR-Qwen3 integration and the full model
comparison workflow have not been added yet.

The sample rows in `dataset/reference_transcripts.csv` are fictional
placeholders, not verified transcripts. Replace every placeholder filename and
transcript with the correct values for the corresponding real audio before
using the data for evaluation.

## Project layout

- `audio/` — audio recordings used for testing.
- `dataset/` — transcripts and other dataset files used to organize or evaluate
  the recordings. `reference_transcripts.csv` contains placeholder examples
  that must be replaced with audio-matched transcripts.
- `results/` — model outputs and comparison results.
- `audio_16k/` — converted mono WAV files at 16,000 Hz, created by
  `src/convert_audio.py`; originals in `audio/` are not modified.
- `src/` — Python source code. `audio_info.py` reports basic metadata for files
  in `audio/`, `convert_audio.py` converts WAV files for ASR experiments, and
  `verify_audio_16k.py` checks the converted files' format. `sarvam_test.py`
  tests transcription with Sarvam Saaras v4.
- `requirements.txt` — initial Python package dependencies.

## Windows 11 setup

When you are ready to install the dependencies, open PowerShell in this folder,
create and activate a virtual environment, then install the packages:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

These are instructions only; no packages have been installed as part of this
project setup.

## Display audio file information

After activating the virtual environment and installing the dependencies,
place audio files in `audio/` and run this command from the project folder in
PowerShell:

```powershell
py src\audio_info.py
```

The script displays each file's name, duration, sample rate, and channel count.
Files it cannot read or support are reported, and the script continues with
other files. This script does not call a speech recognition API.

## Convert WAV files for ASR

Place WAV recordings in `audio/`. From the project folder in PowerShell, run:

```powershell
py src\convert_audio.py
```

The script writes 16,000 Hz mono WAV copies to `audio_16k/`, keeping each
original filename and leaving the recordings in `audio/` unchanged. It reports
the original and converted sample rates and channel counts for each successful
conversion. Conversion uses `soundfile` to read and write audio and SciPy to
resample it; both are listed in `requirements.txt`.

## Verify converted WAV files

From the project folder in PowerShell, run:

```powershell
py src\verify_audio_16k.py
```

The script reads WAV metadata from `audio_16k/` and reports each filename,
sample rate, channel count, and duration. It prints a success message for files
that are 16,000 Hz and mono, or a warning if they do not match. It only reads
file metadata and does not change any audio files.

## Test Sarvam Saaras v4

Create a `.env` file in the project root and add your Sarvam API key:

```text
SARVAM_API_KEY=your_api_key_here
```

Place `tanglish_001.wav` through `tanglish_005.wav` in `audio_16k/`. With the
virtual environment active and project dependencies installed, run this from
the project folder in PowerShell:

```powershell
py src\sarvam_test.py
```

The script sends each audio file to Sarvam separately using the `saaras:v4`
model in `codemix` mode, prints each filename and transcript, and saves the
transcripts as `results/sarvam_tanglish_001_codemix.txt` through
`results/sarvam_tanglish_005_codemix.txt`. A failure for one recording does not
stop the remaining tests. The API key is read from `.env` and is not printed.
