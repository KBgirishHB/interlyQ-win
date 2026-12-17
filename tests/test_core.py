"""Unit tests for the Qt-free core. Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import stt  # noqa: E402
from core.ai_engine import AIError, parse_json  # noqa: E402

# The tests feed synthetic tones as "speech": use the plain energy gate (Silero rightly says a
# tone isn't speech) and never load a Whisper model here.
stt.SETTINGS.update({"vad": "energy", "engine": "google"})
from core.bookmarks import BookmarkManager  # noqa: E402
from core.config import Config  # noqa: E402
from core.instructor import Instructor  # noqa: E402
from core.memory import Memory  # noqa: E402
from core.question_extractor import (build_user_prompt, extract_questions, extract_topic,  # noqa: E402
                                     is_extraction_mode, parse_teach_request)


class FakeEngine:
    def __init__(self, reply):
        self.reply = reply

    def chat(self, *args, **kwargs):
        return self.reply


class ExtractorTests(unittest.TestCase):
    def test_modes(self):
        self.assertFalse(is_extraction_mode("hello there"))
        self.assertTrue(is_extraction_mode("What is DNS?"))
        self.assertTrue(is_extraction_mode("x" * 31))

    def test_extracts_questions_from_conversation(self):
        convo = ("Interviewer: Thanks for joining. What is a REST API?\n"
                 "Candidate: It's an interface style.\n"
                 "Interviewer: How does it differ from GraphQL?")
        qs = extract_questions(convo)
        self.assertEqual(qs, ["What is a REST API?", "How does it differ from GraphQL?"])
        prompt, mode, _ = build_user_prompt(convo)
        self.assertEqual(mode, "extraction")
        self.assertIn("Detected questions", prompt)

    def test_short_question_sent_as_is(self):
        prompt, _, _ = build_user_prompt("What is DNS?")
        self.assertEqual(prompt, "What is DNS?")

    def test_teach_and_topic(self):
        self.assertEqual(parse_teach_request("Teach me about Kubernetes networking?"), "Kubernetes networking")
        self.assertIsNone(parse_teach_request("what is teaching"))
        self.assertEqual(extract_topic("What is the difference between TCP and UDP?"), "TCP UDP")


class LiveMeetingTests(unittest.TestCase):
    def test_spoken_question_detection(self):
        from core.question_extractor import looks_like_question
        self.assertTrue(looks_like_question("so what is the difference between tcp and udp"))
        self.assertTrue(looks_like_question("okay can you walk us through your last project"))
        self.assertTrue(looks_like_question("tell me about yourself"))
        self.assertFalse(looks_like_question("thanks everyone for joining today"))

    def test_context_autocorrect(self):
        from core.question_extractor import autocorrect, context_terms
        terms = context_terms("Network review: SD-WAN rollout, MPLS, BGP, Fortinet firewall policy")
        self.assertIn("SD-WAN", terms)
        fixed = autocorrect("did someone have configured the SD VAN into the network", terms)
        self.assertEqual(fixed, "did someone have configured the SD-WAN into the network")
        self.assertEqual(autocorrect("is fortinet supported?", terms), "is Fortinet supported?")
        # ordinary words are left alone
        self.assertEqual(autocorrect("can you explain the policy", terms), "can you explain the policy")

    def test_misheard_sdwan_by_sound_and_alias(self):
        from core.question_extractor import autocorrect, context_aliases, context_terms
        ctx = "Network team review of our SD-WAN rollout, MPLS, BGP, Fortinet firewalls."
        terms = context_terms(ctx)
        # the two real mishearings, with no alias written
        self.assertEqual(autocorrect("did someone have configured the SSB Bank into the network", terms),
                         "did someone have configured the SD-WAN into the network")
        self.assertEqual(autocorrect("has anyone set up SD VAN", terms), "has anyone set up SD-WAN")
        # ordinary words must not turn into acronyms
        for plain in ("we need a backup plan", "the bank network is slow", "send the bandwidth report"):
            self.assertEqual(autocorrect(plain, terms), plain)
        # alias lines from the context box win, and their right side is not a term
        ctx2 = ctx + "\nSD-WAN = SSB Bank, ESD one"
        terms2, aliases = context_terms(ctx2), context_aliases(ctx2)
        self.assertNotIn("SSB", terms2)
        self.assertEqual(autocorrect("is ESD one live", terms2, aliases), "is SD-WAN live")

    def test_pick_alternative(self):
        from core.question_extractor import pick_alternative
        opts = ["did someone configure SSB Bank", "did someone configure SD-WAN", "did someone configure SD one"]
        self.assertEqual(pick_alternative(opts, ["SD-WAN", "MPLS"]), opts[1])
        self.assertEqual(pick_alternative(opts, []), opts[0])

    def test_fragments_and_followups(self):
        from core.question_extractor import continues, is_followup, is_incomplete, question_start
        self.assertTrue(question_start("um can you"))
        self.assertTrue(is_incomplete("did someone have configured the SD-WAN into the"))
        self.assertFalse(is_incomplete("did someone configure SD-WAN in the network"))
        self.assertTrue(continues("into the network"))
        self.assertTrue(is_followup("and what about MPLS"))
        self.assertTrue(is_followup("what if it fails"))
        self.assertFalse(is_followup("thanks everyone"))

    def test_speaker_stream_buffering(self):
        import numpy as np
        from core.system_audio import RATE, SystemAudioStream
        s = SystemAudioStream()
        s.push(np.full(4800, 0.5, dtype=np.float32))      # 100 ms at 48 kHz -> 1600 samples
        block, _ = s.read(800)
        self.assertEqual(block.shape, (800, 1))
        self.assertEqual(int(block[0, 0]), int(0.5 * 32767))
        s.read(800)
        silent, _ = s.read(160)                             # nothing playing -> silence, not a hang
        self.assertFalse(silent.any())
        self.assertEqual(RATE, 16000)

    def test_meeting_survives_silence(self):
        import threading
        import numpy as np
        from core.audio_manager import Cancelled, VoiceRecorder

        class Fake:  # 3 s silence, 0.5 s speech, then silence
            def __init__(self):
                self.n = 0

            def read(self, frames):
                self.n += 1
                loud = 60 <= self.n < 70
                return np.full((frames, 1), 8000 if loud else 0, dtype=np.int16), False

        rec = VoiceRecorder(silence_seconds=0.5, max_seconds=1, no_speech_timeout=float("inf"))
        rec_time = [0.0]
        import core.audio_manager as am
        real = am.time.time
        am.time.time = lambda: rec_time.__setitem__(0, rec_time[0] + 0.05) or rec_time[0]
        try:
            pcm, rate = rec.capture(Fake(), 16000, threading.Event())
        finally:
            am.time.time = real
        self.assertGreater(len(pcm), 0)
        stopped = threading.Event()
        stopped.set()
        with self.assertRaises(Cancelled):
            rec.capture(Fake(), 16000, stopped)

    def test_config_migration_v1(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text(json.dumps({"max_tokens": {"meeting": 180},
                                        "meeting": {"silence_seconds": 0.8, "context": "SD-WAN review"}}))
            cfg = Config(path)
            self.assertEqual(cfg.get("max_tokens")["meeting"], 230)  # v6: short live answers
            self.assertEqual(cfg.get("meeting")["silence_seconds"], 0.5)  # v4: VAD -> shorter pause
            self.assertEqual(cfg.get("meeting")["profile"]["topic"], "SD-WAN review")  # old box -> Topic tab
            self.assertEqual(cfg.get("meeting")["profile"]["roles"], "")
            self.assertEqual(cfg.get("config_version"), Config.CONFIG_VERSION)
            self.assertIn("127.0.0.1", cfg.get("providers")["ollama"]["endpoint"])
            self.assertEqual(cfg.get("stt")["engine"], "auto")

    def test_auto_model_and_thinking(self):
        from core.ai_engine import _drop_think, fastest, is_thinking_model
        models = [{"name": "qwen2.5:7b", "size": 4_700_000_000}, {"name": "phi4-mini:latest", "size": 2_500_000_000},
                  {"name": "qwen3:4b", "size": 2_600_000_000}, {"name": "qwen2.5:3b", "size": 1_900_000_000},
                  {"name": "nomic-embed-text:latest", "size": 270_000_000}]
        self.assertEqual(fastest(models), "qwen2.5:3b")          # smallest chat model, embeddings skipped
        self.assertIsNone(fastest([]))
        self.assertTrue(is_thinking_model("qwen3:4b"))
        self.assertFalse(is_thinking_model("qwen3:4b-instruct-2507-q4_K_M"))
        self.assertFalse(is_thinking_model("qwen2.5:3b"))
        text, inside = _drop_think("<think>hmm", False)
        self.assertEqual((text, inside), ("", True))
        self.assertEqual(_drop_think("ok</think>Hello", True), ("Hello", False))
        with tempfile.TemporaryDirectory() as tmp:
            import json
            path = Path(tmp) / "c.json"
            path.write_text(json.dumps({"config_version": 4,
                                        "providers": {"ollama": {"model": "qwen2.5:7b"}}}))
            self.assertEqual(Config(path).get("providers")["ollama"]["model"], "auto")
            path.write_text(json.dumps({"config_version": 4, "providers": {"ollama": {"model": "phi4-mini"}}}))
            self.assertEqual(Config(path).get("providers")["ollama"]["model"], "phi4-mini")  # own choice kept

    def test_examples_pick_top_two(self):
        from core.examples_index import ExampleIndex
        idx = ExampleIndex("Acme, Pune: site-to-site VPN on FortiGate with IPsec\n"
                           "Acme, Chennai: SD-WAN on 12 branches replaced MPLS\n"
                           "Acme, Delhi: Wi-Fi survey for the new office\n"
                           "Acme, Mumbai: BGP peering with two ISPs")
        top = idx.search("how does SD-WAN compare with MPLS", 2)
        self.assertEqual(top, ["Acme, Chennai: SD-WAN on 12 branches replaced MPLS"])  # only real matches
        self.assertEqual(len(idx.search("vpn or bgp", 2)), 2)
        self.assertIn("VPN", idx.search("explain an ipsec vpn tunnel", 1)[0])
        self.assertEqual(ExampleIndex("").search("anything"), [])

    def test_cpu_fast_mode_prompt_is_small(self):
        from core.ai_engine import (MEETING_FAST_PROMPT, MEETING_PROMPT, AIEngine, meeting_brief_fast,
                                    meeting_brief_stable)
        profile = {"topic": "AI security review " * 30, "terms": "NIST, RegEx, prompt injection " * 20,
                   "examples": "Acme, Pune: guardrails", "roles": "AI Security Architect " * 60, "role": "Architect"}
        fast = MEETING_FAST_PROMPT.replace("{context}", meeting_brief_fast(profile))
        full = MEETING_PROMPT.replace("{context}", meeting_brief_stable(profile))
        self.assertLess(len(fast), 2200)               # ~550 tokens at most, whatever the tabs hold
        self.assertLess(len(fast) * 2, len(full))
        self.assertNotIn("Acme, Pune", fast)          # examples go with each question
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(Path(tmp) / "c.json")
            engine = AIEngine(cfg)
            self.assertTrue(engine.fast_mode())        # on by default for the local model
            self.assertEqual(cfg.get("max_tokens")["meeting_fast"], 110)
            cfg.data["provider"] = "groq"
            self.assertFalse(engine.fast_mode())       # cloud models are fast anyway

    def test_weak_gpu_runs_on_cpu(self):
        import subprocess
        import types
        from core import ai_engine
        real_run = subprocess.run
        try:
            for out, weak in [("NVIDIA GeForce GT 710, 2048\n", True), ("NVIDIA GeForce RTX 3060, 12288\n", False),
                              ("", False)]:
                subprocess.run = lambda *a, _o=out, **k: types.SimpleNamespace(stdout=_o)
                self.assertEqual(ai_engine._detect_weak_gpu(), weak, out)
        finally:
            subprocess.run = real_run
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(Path(tmp) / "c.json")
            engine = ai_engine.AIEngine(cfg)
            cfg.data["ollama_gpu"] = "cpu"
            self.assertEqual(engine._ollama_payload("qwen2.5:3b", [], 10)["options"]["num_gpu"], 0)
            cfg.data["ollama_gpu"] = "gpu"
            self.assertNotIn("num_gpu", engine._ollama_payload("qwen2.5:3b", [], 10)["options"])

    def test_stable_brief_keeps_examples_out(self):
        from core.ai_engine import meeting_brief_stable
        brief = meeting_brief_stable({"topic": "SD-WAN review", "examples": "Acme, Pune: VPN",
                                      "roles": "Network Engineer", "role": "", "terms": "SD-WAN"})
        self.assertLess(brief.index("TOPIC"), brief.index("ROLES"))
        self.assertNotIn("Acme", brief)                      # examples go with each question
        self.assertIn("sent with each question", brief)

    def test_stt_falls_back_to_google(self):
        from core import stt
        old = dict(stt.SETTINGS)
        try:
            stt.configure({"engine": "google"})
            self.assertEqual(stt.engine(), "google")
            stt.configure({"engine": "auto"})
            self.assertEqual(stt.engine(), "whisper" if stt.whisper_installed() else "google")
        finally:
            stt.SETTINGS.clear()
            stt.SETTINGS.update(old)

    def test_speaker_capture_follows_device_and_survives_errors(self):
        import types
        from core import system_audio
        names = iter(["Speakers", "Speakers", "Jabra", "Jabra"] + ["Jabra"] * 200)
        state = {"opens": 0}

        class Rec:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def record(self, numframes):
                import numpy as np
                return np.zeros((numframes, 1), dtype=np.float32)

        def get_microphone(id, include_loopback):
            state["opens"] += 1
            if state["opens"] == 2:
                raise RuntimeError("device vanished")       # watchdog retries
            return types.SimpleNamespace(recorder=lambda **k: Rec())

        fake = types.SimpleNamespace(default_speaker=lambda: types.SimpleNamespace(name=next(names)),
                                     get_microphone=get_microphone)
        sys.modules["soundcard"] = fake
        old_check = system_audio.DEVICE_CHECK_SECONDS
        system_audio.DEVICE_CHECK_SECONDS = 0.0
        seen = []
        try:
            s = system_audio.SystemAudioStream()
            s.on_device = seen.append
            system_audio.system_audio_supported = lambda: True
            s.start()
            import time as _t
            end = _t.time() + 5
            while "Jabra" not in seen and _t.time() < end:
                _t.sleep(0.05)
            s.stop()
        finally:
            system_audio.DEVICE_CHECK_SECONDS = old_check
            sys.modules.pop("soundcard", None)
            import importlib
            importlib.reload(system_audio)
        self.assertEqual(seen[:2], ["Speakers", "Jabra"])

    def test_meeting_brief(self):
        from core.ai_engine import MEETING_PROMPT, NO_CONTEXT, meeting_brief
        profile = {"topic": "SD-WAN review", "terms": "", "examples": "Acme, Pune: IPsec VPN",
                   "roles": "Network Engineer: firewalls", "role": ""}
        brief = meeting_brief(profile)
        self.assertIn("REAL-LIFE EXAMPLES:\nAcme, Pune: IPsec VPN", brief)
        self.assertIn("ROLES & RESPONSIBILITIES:\nNetwork Engineer: firewalls", brief)
        self.assertNotIn("KEY TERMS", brief)            # empty tabs are skipped
        self.assertNotIn("None given", brief)
        # no examples and no roles -> the model is told not to claim experience
        self.assertIn("never claim personal experience", meeting_brief({"topic": "BGP"}))
        self.assertEqual(meeting_brief({}), NO_CONTEXT)
        self.assertIn("TOPIC:\nold box", meeting_brief({}, fallback="old box"))
        self.assertIn("{context}", MEETING_PROMPT)

    def test_numbers_are_not_terms(self):
        from core.question_extractor import autocorrect, context_terms
        terms = context_terms("Network Engineer (2023–now), 12 branches, IKEv2")
        self.assertNotIn("2023", terms)
        self.assertIn("IKEv2", terms)
        self.assertEqual(autocorrect("we started in 2024", terms), "we started in 2024")

    def test_streaming_ollama_and_openai(self):
        from core.ai_engine import AIEngine

        class Resp:
            ok, status_code = True, 200
            def __init__(self, lines): self.lines = lines
            def iter_lines(self): return iter(self.lines)
            def __enter__(self): return self
            def __exit__(self, *a): return False

        import json as _json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        sent = {}

        class Fake(BaseHTTPRequestHandler):  # a tiny local "Ollama"
            def log_message(self, *a): pass
            def do_GET(self):
                body = b'{"models":[{"name":"qwen2.5:7b","size":4700000000},{"name":"qwen2.5:3b","size":1900000000}]}'
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                sent.update(_json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                body = (b'{"message":{"content":"\xe2\x80\xa2 Hi"}}\n\n'
                        b'{"message":{"content":" there"},"done":true}\n')
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(Path(tmp) / "c.json")
            cfg.data["providers"]["ollama"]["endpoint"] = f"http://127.0.0.1:{server.server_address[1]}/api/chat"
            engine = AIEngine(cfg)
            got = []
            self.assertEqual(engine.stream_chat([], "s", on_token=got.append), "• Hi there")
            self.assertEqual(got, ["• Hi", " there"])
            self.assertEqual(sent["model"], "qwen2.5:3b")  # Auto -> fastest installed
            server.shutdown()
            cfg.data["provider"] = "groq"
            cfg.data["providers"]["groq"]["api_key"] = "k"
            engine._post = lambda *a, **k: Resp([b'data: {"choices":[{"delta":{"content":"A"}}]}',
                                                 b'data: {"choices":[{"delta":{"content":"B"}}]}',
                                                 b"data: [DONE]"])
            self.assertEqual(engine.stream_chat([], "s"), "AB")


class JsonAndGradingTests(unittest.TestCase):
    def test_parse_json_variants(self):
        self.assertEqual(parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json('Sure! {"a": 2} hope that helps'), {"a": 2})
        with self.assertRaises(AIError):
            parse_json("no json here")

    def test_grade_short(self):
        self.assertTrue(Instructor.grade_short("Photosynthesis", "photosynthesis"))
        self.assertTrue(Instructor.grade_short("Transmission Control Protocol", "transmission control protocol"))
        self.assertFalse(Instructor.grade_short("Mitochondria", "nucleus"))

    def test_quiz_normalization(self):
        reply = ('{"topic": "Net", "questions": ['
                 '{"type": "mcq", "question": "Port of HTTPS?", "options": ["80", "443", "21", "22"], "answer": "B"},'
                 '{"type": "short", "question": "Expand DNS", "answer": "Domain Name System"}]}')
        quiz = Instructor(FakeEngine(reply)).generate_quiz("networking", is_topic=True)
        mcq = quiz["questions"][0]
        self.assertEqual(mcq["options"][mcq["answer"]], "443")
        self.assertEqual(quiz["questions"][1]["type"], "short")

    def test_flashcards_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "flashcards.json"
            reply = '{"topic": "HTTP", "cards": [{"q": "What is 404?", "a": "Not found."}]}'
            inst = Instructor(FakeEngine(reply), flashcards_path=path)
            deck = inst.generate_flashcards("HTTP status codes", is_topic=True)
            self.assertEqual(deck["cards"][0]["a"], "Not found.")
            self.assertEqual(len(inst.load_decks()), 1)


class StorageTests(unittest.TestCase):
    def test_memory_prunes_to_last_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            mem = Memory(Path(tmp) / "m.db", max_turns=2)
            for i in range(5):
                mem.add("user", f"q{i}")
                mem.add("assistant", f"a{i}")
            self.assertEqual(mem.count(), 4)
            self.assertEqual(mem.recent()[0]["content"], "q3")
            mem.clear()
            self.assertEqual(mem.count(), 0)
            mem.close()

    def test_bookmarks_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            bm = BookmarkManager(Path(tmp) / "b.json")
            bid = bm.add("What is DNS?", "• Resolves names to IPs")
            out = Path(tmp) / "notes.md"
            self.assertEqual(bm.export_markdown(out), 1)
            self.assertIn("Resolves names", out.read_text("utf-8"))
            bm.remove(bid)
            self.assertEqual(bm.all(), [])

    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(Path(tmp) / "config.json")
            cfg.set("opacity", 40)
            cfg.record_question("dns")
            again = Config(Path(tmp) / "config.json")
            self.assertEqual(again.get("opacity"), 40)
            self.assertEqual(again.get("stats")["questions"], 1)
            self.assertIn("max_tokens", again.data)  # defaults merged in


if __name__ == "__main__":
    unittest.main()
