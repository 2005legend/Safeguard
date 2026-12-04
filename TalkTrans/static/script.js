
const recordBtn = document.getElementById("recordBtn");
const stopBtn = document.getElementById("stopBtn");
const audioUpload = document.getElementById("audioUpload");
const fileName = document.getElementById("fileName");
const audioPreview = document.getElementById("audioPreview");
const processBtn = document.getElementById("processBtn");

const recordStatus = document.getElementById("recordStatus");
const processingStatus = document.getElementById("processingStatus");

const resultsSection = document.getElementById("resultsSection");
const codemixResult = document.getElementById("codemixResult");
const englishResult = document.getElementById("englishResult");
const responseTime = document.getElementById("responseTime");

let mediaRecorder = null;
let audioChunks = [];
let selectedAudio = null;
let recordingTimer = null;
let recordingSeconds = 0;

const MAX_RECORDING_SECONDS = 30;

function setSelectedAudio(file) {
    selectedAudio = file;

    audioPreview.src = URL.createObjectURL(file);
    audioPreview.hidden = false;

    fileName.textContent = file.name;
    processBtn.disabled = false;

    resultsSection.hidden = true;
    processingStatus.textContent = "";
}

recordBtn.addEventListener("click", async () => {
    try {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            throw new Error("Microphone recording is not supported here. Use localhost or HTTPS.");
        }

        const stream = await navigator.mediaDevices.getUserMedia({
            audio: true
        });

        audioChunks = [];
        recordingSeconds = 0;

        mediaRecorder = new MediaRecorder(stream);

        mediaRecorder.ondataavailable = (event) => {
            if (event.data.size > 0) {
                audioChunks.push(event.data);
            }
        };

        mediaRecorder.onstop = () => {
            clearInterval(recordingTimer);
            stream.getTracks().forEach(track => track.stop());

            const audioBlob = new Blob(audioChunks, {
                type: mediaRecorder.mimeType
            });

            const extension = audioBlob.type.includes("ogg")
                ? "ogg"
                : audioBlob.type.includes("mp4")
                    ? "m4a"
                    : "webm";

            const audioFile = new File(
                [audioBlob],
                `adaptix_recording.${extension}`,
                { type: audioBlob.type }
            );

            setSelectedAudio(audioFile);
            recordStatus.textContent = "Recording completed. Ready to translate.";
        };

        mediaRecorder.start();

        recordBtn.disabled = true;
        stopBtn.disabled = false;

        recordStatus.textContent = "Recording... 0 seconds";

        recordingTimer = setInterval(() => {
            recordingSeconds++;

            recordStatus.textContent =
                `Recording... ${recordingSeconds} seconds`;

            if (recordingSeconds >= MAX_RECORDING_SECONDS) {
                mediaRecorder.stop();
                recordBtn.disabled = false;
                stopBtn.disabled = true;
            }
        }, 1000);

    } catch (error) {
        recordStatus.textContent = error.message;
    }
});

stopBtn.addEventListener("click", () => {
    if (mediaRecorder && mediaRecorder.state === "recording") {
        mediaRecorder.stop();
        recordBtn.disabled = false;
        stopBtn.disabled = true;
    }
});

audioUpload.addEventListener("change", () => {
    const file = audioUpload.files[0];

    if (!file) return;

    const allowedTypes = [
        "audio/wav",
        "audio/x-wav",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/x-m4a",
        "audio/webm",
        "audio/ogg",
        "audio/flac"
    ];

    const allowedExtensions = /\.(wav|mp3|m4a|webm|ogg|flac)$/i;

    if (!allowedExtensions.test(file.name)) {
        fileName.textContent = "Unsupported audio format.";
        processBtn.disabled = true;
        return;
    }

    if (file.size > 15 * 1024 * 1024) {
        fileName.textContent = "File is larger than 15 MB.";
        processBtn.disabled = true;
        return;
    }

    setSelectedAudio(file);
});

processBtn.addEventListener("click", async () => {
    if (!selectedAudio) return;

    const formData = new FormData();
    formData.append("audio", selectedAudio);

    processBtn.disabled = true;
    processingStatus.textContent = "Processing your audio with Sarvam...";
    resultsSection.hidden = true;

    try {
        const response = await fetch("/transcribe", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Translation failed.");
        }

        codemixResult.textContent =
            data.codemix || "Codemix transcript unavailable.";

        englishResult.textContent =
            data.english || "English translation unavailable.";

        responseTime.textContent =
            `Total API processing time: ${data.response_time} seconds`;

        if (data.error) {
            processingStatus.textContent = data.error;
        } else {
            processingStatus.textContent = "Translation completed successfully!";
        }

        resultsSection.hidden = false;

    } catch (error) {
        processingStatus.textContent = error.message;

    } finally {
        processBtn.disabled = !selectedAudio;
    }
});

document.querySelectorAll(".copy-btn").forEach(button => {
    button.addEventListener("click", async () => {
        const target = document.getElementById(button.dataset.target);

        try {
            await navigator.clipboard.writeText(target.textContent);

            const originalText = button.textContent;
            button.textContent = "Copied!";

            setTimeout(() => {
                button.textContent = originalText;
            }, 1500);

        } catch {
            button.textContent = "Copy failed";
        }
    });
});
