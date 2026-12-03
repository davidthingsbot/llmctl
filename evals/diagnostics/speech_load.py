#!/usr/bin/env python3
"""Speech load beside a chat model: Kokoro speaks a sentence, whisper transcribes it,
back to back, for --seconds. Records each leg's latency and audio length so a
concurrency sweep run at the same time shows what speech costs the LLM, and what
the LLM costs speech.

  python3 evals/diagnostics/speech_load.py --seconds 120 --out run/speech.json

Stdlib only; uses the llmctl services' OpenAI-compatible endpoints.
"""
import argparse
import io
import json
import statistics
import time
import urllib.request
import uuid
import wave

SENTENCES = [
    "Move the gearbox drawing next to the bill of materials and open the torque table.",
    "Remind me tomorrow at nine to call the supplier about the bearing delay.",
    "What is the clearance between the shaft and the bushing on revision C?",
    "Summarise the last three messages from the machining group in two lines.",
]


def speak(base, text):
    body = json.dumps({"model": "kokoro", "voice": "af_heart", "input": text, "response_format": "wav"}).encode()
    t0 = time.time()
    with urllib.request.urlopen(urllib.request.Request(base + "/audio/speech", body, {"Content-Type": "application/json"}), timeout=120) as r:
        audio = r.read()
    with wave.open(io.BytesIO(audio)) as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
    # Streamed WAVs carry a placeholder frame count, so measure from the data size.
    data = audio.find(b"data")
    secs = (len(audio) - (data + 8 if data >= 0 else 44)) / (rate * width * channels)
    return audio, time.time() - t0, secs


def transcribe(base, audio):
    boundary = uuid.uuid4().hex
    parts = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-1\r\n"
             f"--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\njson\r\n"
             f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"s.wav\"\r\nContent-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{boundary}--\r\n".encode()
    t0 = time.time()
    req = urllib.request.Request(base + "/audio/transcriptions", parts, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        text = json.load(r).get("text", "")
    return text, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tts", default="http://127.0.0.1:19460/v1")
    ap.add_argument("--stt", default="http://127.0.0.1:19450/v1")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows, end, i = [], time.time() + a.seconds, 0
    while time.time() < end:
        text = SENTENCES[i % len(SENTENCES)]; i += 1
        try:
            audio, tts_s, audio_s = speak(a.tts, text)
            heard, stt_s = transcribe(a.stt, audio)
            rows.append({"tts_s": round(tts_s, 3), "stt_s": round(stt_s, 3), "audio_s": round(audio_s, 2),
                         "ok": text.split()[0].lower() in heard.lower()})
        except Exception as e:
            rows.append({"error": repr(e)[:200]})
    good = [r for r in rows if "error" not in r]
    summary = {"rounds": len(rows), "errors": len(rows) - len(good), "recognised": sum(r["ok"] for r in good),
               "tts_median_s": statistics.median([r["tts_s"] for r in good]) if good else None,
               "stt_median_s": statistics.median([r["stt_s"] for r in good]) if good else None,
               "audio_median_s": statistics.median([r["audio_s"] for r in good]) if good else None,
               "rows": rows}
    with open(a.out, "w") as f: json.dump(summary, f, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}))


if __name__ == "__main__":
    main()
