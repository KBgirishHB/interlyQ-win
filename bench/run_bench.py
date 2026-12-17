"""Benchmark: recorded WAV files -> speech-to-text -> question detection -> model, repeatably.

Bypasses loopback capture, so every run gets the same audio. Measures per clip:
  stt_s          speech-to-text time (end of speech -> text)
  first_word_s   end of speech -> first word of the answer on the overlay (stt + model first token)
  full_answer_s  end of speech -> complete answer
  wer            word error rate vs the reference transcript (needs `pip install jiwer`)
  question_ok    question detection matched the expected label

Clips: put `name.wav` (16-bit PCM, mono or stereo, any rate) in a folder, optionally with
`name.txt` holding the exact words spoken. A clip counts as a question when its .txt ends
with "?" or its file name starts with "q_".

Run from the interlyQ-win folder:
  venv\\Scripts\\python.exe bench\\run_bench.py --wav-dir bench\\clips
  venv\\Scripts\\python.exe bench\\run_bench.py --wav-dir bench\\clips --model qwen3:4b-instruct --stt whisper --whisper-model base.en
Results: bench/results/<model>_<stt>_<time>.json — compare them and pick the defaults from the data.
"""
import argparse
import json
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from core import stt  # noqa: E402
from core.ai_engine import MEETING_PROMPT, AIEngine, meeting_brief_stable  # noqa: E402
from core.audio_manager import AudioError, VoiceRecorder  # noqa: E402
from core.config import Config  # noqa: E402
from core.question_extractor import looks_like_question  # noqa: E402


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"{path.name}: needs 16-bit PCM")
    audio = np.frombuffer(raw, dtype=np.int16)
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1).astype(np.int16)
    return audio.tobytes(), rate


def wer(reference, hypothesis):
    try:
        import jiwer
    except ImportError:
        return None
    return round(jiwer.wer(reference.lower(), hypothesis.lower()), 3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wav-dir", required=True)
    ap.add_argument("--model", help="Ollama model (default: the one in config.json)")
    ap.add_argument("--stt", choices=["whisper", "google"], default="whisper")
    ap.add_argument("--whisper-model", default=None, help="small.en, distil-small.en, base.en…")
    ap.add_argument("--language", default="en-US")
    ap.add_argument("--no-llm", action="store_true", help="only measure speech-to-text")
    args = ap.parse_args()

    cfg = Config()
    if args.model:
        cfg.data["providers"]["ollama"]["model"] = args.model
    stt.configure(cfg.get("stt"))
    stt.SETTINGS["engine"] = args.stt
    if args.whisper_model:
        stt.SETTINGS["whisper_model"] = args.whisper_model
    engine = AIEngine(cfg)
    m = cfg.get("meeting", {})
    system = MEETING_PROMPT.replace("{context}", meeting_brief_stable(m.get("profile"), m.get("context", "")))
    model = cfg.provider_settings("ollama")["model"]

    if args.stt == "whisper":
        t = time.perf_counter()
        stt.load_model()
        print(f"whisper {stt.SETTINGS['whisper_model']} loaded in {time.perf_counter() - t:.1f}s")
    if not args.no_llm:
        t = time.perf_counter()
        engine.warm_up(system)
        print(f"{model} warmed up in {time.perf_counter() - t:.1f}s")

    rows = []
    for wav in sorted(Path(args.wav_dir).glob("*.wav")):
        ref_file = wav.with_suffix(".txt")
        reference = ref_file.read_text("utf-8").strip() if ref_file.exists() else ""
        expected_q = reference.endswith("?") or wav.name.lower().startswith("q_")
        pcm, rate = read_wav(wav)
        row = {"clip": wav.name, "seconds": round(len(pcm) / 2 / rate, 2)}
        t0 = time.perf_counter()
        try:
            text = VoiceRecorder.transcribe(pcm, rate, args.language)
        except AudioError as exc:
            text, row["stt_error"] = "", str(exc)
        row["stt_s"] = round(time.perf_counter() - t0, 3)
        row["text"] = text
        if reference:
            row["reference"], row["wer"] = reference, wer(reference, text)
        detected = looks_like_question(text) if text else False
        row["question_detected"], row["question_expected"] = detected, expected_q
        row["question_ok"] = detected == expected_q
        if detected and not args.no_llm:
            first = []
            try:
                answer = engine.stream_chat([{"role": "user", "content": f"Latest question: {text}"}], system,
                                            task="meeting",
                                            on_token=lambda p: first or first.append(time.perf_counter()))
                row["first_word_s"] = round((first[0] if first else time.perf_counter()) - t0, 3)
                row["full_answer_s"] = round(time.perf_counter() - t0, 3)
                row["answer_words"] = len(answer.split())
            except Exception as exc:
                row["llm_error"] = str(exc)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))

    def avg(key):
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return round(sum(vals) / len(vals), 3) if vals else None

    summary = {"model": model, "stt": args.stt,
               "whisper_model": stt.SETTINGS["whisper_model"] if args.stt == "whisper" else None,
               "clips": len(rows), "avg_stt_s": avg("stt_s"), "avg_first_word_s": avg("first_word_s"),
               "avg_full_answer_s": avg("full_answer_s"), "avg_wer": avg("wer"),
               "question_accuracy": round(sum(r["question_ok"] for r in rows) / len(rows), 3) if rows else None}
    out = ROOT / "bench" / "results"
    out.mkdir(parents=True, exist_ok=True)
    name = f"{model.replace(':', '-').replace('/', '-')}_{args.stt}_{time.strftime('%Y%m%d-%H%M%S')}.json"
    (out / name).write_text(json.dumps({"summary": summary, "clips": rows}, indent=2, ensure_ascii=False), "utf-8")
    print("\nSUMMARY", json.dumps(summary, indent=2))
    print("saved", out / name)


if __name__ == "__main__":
    main()
