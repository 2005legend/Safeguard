
import os
import tempfile
from pathlib import Path

from flask import Flask, render_template, request, jsonify
from werkzeug.utils import secure_filename

from sarvam_service import transcribe_audio

app = Flask(
    __name__,
    template_folder="../templates",
    static_folder="../static"
)

app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    "wav", "mp3", "m4a", "webm", "ogg", "flac"
}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/transcribe", methods=["POST"])
def transcribe():

    if "audio" not in request.files:
        return jsonify({"error": "No audio file was received."}), 400

    audio = request.files["audio"]

    if not audio.filename:
        return jsonify({"error": "Please select or record an audio file."}), 400

    if not allowed_file(audio.filename):
        return jsonify({"error": "Unsupported audio format."}), 400

    suffix = Path(secure_filename(audio.filename)).suffix.lower()

    if not suffix:
        suffix = ".wav"

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix
        ) as temp_audio:
            temp_path = temp_audio.name
            audio.save(temp_path)

        results = transcribe_audio(temp_path)

        return jsonify(results)

    except ValueError as error:
        return jsonify({"error": str(error)}), 500

    except RuntimeError as error:
        return jsonify({"error": str(error)}), 502

    except Exception:
        app.logger.exception("Unexpected transcription error")
        return jsonify({
            "error": "Something went wrong while processing the audio."
        }), 500

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "error": "Audio file is too large. Maximum upload size is 15 MB."
    }), 413


if __name__ == "__main__":
    app.run(debug=True)
