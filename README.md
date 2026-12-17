<div align="center">

<img src="assets/banner.svg" alt="interlyQ: live meeting copilot" width="820">

# interlyQ for Windows

### Hears the question. Streams the answer.

A small, always-on-top AI copilot for meetings. It listens to the call, spots each question as it's asked<br>
and streams a **confident, one-paragraph answer** word by word, running **locally on your PC** with Ollama.

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](requirements.txt)
[![PySide6](https://img.shields.io/badge/UI-PySide6%20(LGPL)-41cd52)](https://doc.qt.io/qtforpython-6/)
[![Local-first](https://img.shields.io/badge/local--first-Ollama-00A8FF)](#step-2-install-ollama-and-the-qwen25-model)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?logo=windows)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Install](#install-step-by-step) · [Live Meeting](#live-meeting-mode) · [Shortcuts](#keyboard-shortcuts) · [Troubleshooting](#troubleshooting) · [Update](#updating-to-a-new-version)

Created by **Girish HB** · Mac users: use the **interlyQ** macOS edition.

</div>

---

## What it does

- 🎙 **Live Meeting mode.** Starts by itself, listens all the time and answers questions as they're asked.
- 🔊 **Hears the call, not you.** It listens to what the PC *plays* (speakers, a USB or Bluetooth headset, earbuds), so your own spoken answers are never taken as questions. No drivers needed.
- 🧭 **Meeting setup template.** Before it starts listening, you fill in 5 tabs: topic, key terms, real-life examples, roles & responsibilities, and your role. That becomes the model's memory for the meeting. Misheard terms are corrected ("SD VAN" or "SSB Bank" becomes **SD-WAN**).
- 🗣 **Answers you can say out loud.** Natural and conversational ("Let me explain it the simple way…"), with a real-life example from your own projects.
- 🔗 **Understands follow-ups.** "And how long did it take?" is answered as part of the earlier question. A question broken up by a pause is joined back together.
- ⚡ **Streaming answers.** One confident paragraph of 3–5 sentences, starting with the direct answer. A new question interrupts the old answer straight away (⏭).
- 📝 **Speech-to-text on your PC.** Local Whisper with your key terms as hints, and Silero VAD to ignore music and clicks. No audio leaves the PC.
- 🎧 **Follows your headset.** Plug in or switch the playback device and it keeps listening on the new one.
- ✅ **Setup check.** On start, each requirement is checked one by one with the fix to copy.
- 🙈 **Optional hide from screen share** (off by default). You see the window; Teams, Zoom, Meet and screen recordings don't.
- 📌 **Always on top,** including over full-screen meetings. Lives in the taskbar tray.
- 📖 **Teach Me, 🃏 flashcards, ❓ quizzes, ⭐ bookmarks.** Turn a meeting into study notes afterwards.
- 🔀 **Three AI providers.** Ollama (local, default), Groq or NVIDIA NIM, with automatic fallback.

## Requirements

| | |
|---|---|
| PC | **Windows 10 (version 2004 or newer) or Windows 11**, 64-bit |
| Memory | 16 GB RAM recommended for `qwen2.5:7b`; 8 GB works with `qwen2.5:3b`. An NVIDIA or AMD GPU makes it faster |
| Disk | About 6 GB (Python packages about 1 GB, qwen2.5:7b about 4.7 GB, Whisper small.en about 250 MB) |
| Internet | Only for the install and the one-time model downloads. Meetings run offline with local Whisper |
| Tools | Python 3.10+ and Ollama. Install steps are below. **VS Code is not needed.** |

---

## Install, step by step

Open **PowerShell** (press **Win**, type *PowerShell*, press Enter) and follow the steps in order. Each step only needs doing once.

### Step 1: Install Python 3.12

**Option A: winget** (built into Windows 10/11):

```powershell
winget install -e --id Python.Python.3.12
```

**Option B: installer.** Download it from [python.org/downloads/windows](https://www.python.org/downloads/windows/). On the first screen, tick **"Add python.exe to PATH"**, then click **Install Now**.

Close PowerShell, open a new window and check:

```powershell
py --version
```

If typing `python` opens the Microsoft Store, turn off the store aliases: Settings → Apps → Advanced app settings → **App execution aliases** → switch off **python.exe** and **python3.exe**.

### Step 2: Install Ollama and the qwen2.5 model

**Option A: installer (easiest).** Download **OllamaSetup.exe** from [ollama.com/download/windows](https://ollama.com/download/windows) and run it. 🦙 appears in the taskbar tray, and Ollama starts with Windows.

**Option B: winget.**

```powershell
winget install -e --id Ollama.Ollama
```

Open a **new** PowerShell window and download the model (about 4.7 GB, one time). Model page: [ollama.com/library/qwen2.5](https://ollama.com/library/qwen2.5)

```powershell
ollama pull qwen2.5:7b
ollama list                          # should show qwen2.5:7b
curl.exe http://localhost:11434      # should print "Ollama is running"
```

You don't need to keep `ollama run qwen2.5:7b` open. interlyQ talks to the Ollama background service directly.

| Your PC | Model to pull | Size |
|---|---|---|
| 8 GB RAM | `qwen2.5:3b` | ~1.9 GB |
| **16 GB RAM, or a GPU with 6 GB+** | **`qwen2.5:7b`** (default) | ~4.7 GB |
| 32 GB RAM, or a GPU with 12 GB+ | `qwen2.5:14b` | ~9 GB |

More detail: [INSTALL_OLLAMA.md](INSTALL_OLLAMA.md).

### Step 3: Download interlyQ

**Option A: Download ZIP.**
1. On the GitHub page, click **Code → Download ZIP**.
2. **Before you extract it:** right-click the zip → **Properties** → tick **Unblock** → **OK**. Otherwise Windows blocks `run.bat`.
3. Right-click the zip → **Extract All…**, for example to `C:\Users\<you>\interlyQ-win`.

**Option B: git.**

```powershell
cd $HOME; git clone https://github.com/KBgirishHB/interlyQ-win.git
```

If you extracted without unblocking first, fix it in the folder:

```powershell
Get-ChildItem -Recurse "$HOME\interlyQ-win" | Unblock-File
```

### Step 4: Start interlyQ

**Double-click `run.bat`.** If Windows shows "Windows protected your PC", click **More info → Run anyway**.

The first run takes about 2 minutes. It finds Python 3.10+, creates a `venv` folder, installs the requirements, starts Ollama and opens interlyQ. Later runs start in seconds.

To see error messages, run it from PowerShell with `.\run.bat debug`. That keeps the window open.

### Step 5: Permissions

| Windows asks for | Why |
|---|---|
| **Microphone** (Settings → Privacy & security → Microphone → **Let desktop apps access your microphone**) | Only for 🎤 voice questions and the optional mic mode |
| Firewall prompt for Python or Ollama | Choose **Private networks**. interlyQ only talks to Ollama on `localhost` |

Listening to the speakers needs **no permission** on Windows.

### Step 6: First meeting

1. **Join the call first**, then start interlyQ (or restart Live Meeting with Ctrl+L twice). interlyQ listens to the playback device that is the Windows default **when Live Meeting starts**.
2. The **Setup check** window opens first and checks each requirement one by one: Python, Python packages, Ollama, the qwen2.5:7b model, speaker capture, local speech-to-text (optional) and the Google speech service (optional, only without local Whisper).
   - ❌ shows what is missing, with the command to **Copy** into PowerShell and an **Open download page** button.
   - After fixing a step, press **Check** on it. It turns into a green ✅ and its title is struck through.
   - When every required step is ✅, **Start interlyQ** is enabled. Next time the window appears only if something is missing. Open it any time from **🎓 → ✅ Setup check…**.
3. Look for the interlyQ window and its **tray icon** (click **^** in the taskbar if it's hidden). The green **●** means the model is reachable.
4. Live Meeting starts by itself and opens the **Live Meeting setup** template. Fill in the tabs (grey example text shows what to write), then click **Start Live Meeting**. See [Live Meeting setup template](#live-meeting-setup-template).
5. **🔴 LIVE** shows in the top bar. Each sentence it hears appears as 🗣, and questions are answered as they stream in.
6. Quick test: play a YouTube video where someone asks a question. It should be answered. When you speak yourself, nothing should appear.

**Tip for Indian English:** close interlyQ, open `config.json` in the folder with Notepad and change `"speech_language": "en-US"` to `"en-IN"`.

---

## Live Meeting mode

| Step | What happens |
|---|---|
| 1 | The sound of the PC's **default playback device** (WASAPI loopback) is captured. If you plug in a headset or switch devices, it follows by itself and shows **🔊 Now listening: …** |
| 2 | **Silero VAD** separates speech from music, keyboard clicks and notification sounds. A sentence ends after a 0.5 s pause |
| 3 | Each sentence is transcribed **on this PC** by Whisper (faster-whisper), with your **Key terms** as hints. Misheard terms are then fixed by spelling, by sound and by your `TERM = heard as` lines |
| 4 | Questions are spotted from Whisper's **?** and from their opening words (*what, how, did, can you, tell me, and what about…*) |
| 5 | Parts of one question are joined. A finished sentence is answered after 0.5 s; one that ends mid-way ("…into the") waits up to 1.6 s for the rest |
| 6 | The answer streams as `❓ full corrected question` followed by a spoken paragraph. Only the **2 real-life examples that best match** the question are sent with it |
| 7 | Follow-ups use the last 4 questions and answers as context. A new question interrupts the current answer (⏭); if the speaker keeps talking, the answer restarts with the full question |

**Speed.** The fixed part of the prompt (rules, Topic, Roles, My role, Key terms) is processed once when Live Meeting starts, and Ollama keeps it cached. Each question then only costs the new text. The audio pipeline runs in separate threads (capture → speech-to-text → question detection → model). A watchdog restarts capture or speech-to-text if either stops.

- **On or off:** 🎙 in the top bar, or **Ctrl+L**. Change the template any time: **🎓 → 🧭 Meeting setup…**
- **In-room meetings (mic instead of speakers):** untick **🎓 → 🔊 Meeting hears speakers, not my mic**, then pick the mic in **🎤 ▼**.
- **Don't start on launch:** set `"auto_start": false` under `meeting` in `config.json`.
- **Afterwards:** **🎓 → Quiz Me** or **Generate Flashcards** turns the meeting into study material.

### Speech-to-text settings (`config.json` → `"stt"`)

| Setting | Default | Options |
|---|---|---|
| `engine` | `auto` (local Whisper when installed, else Google) | `whisper`, `google` |
| `whisper_model` | `small.en` | `distil-small.en` (faster, similar accuracy), `base.en` (slow PC, or when the model also runs on the CPU) |
| `beam_size` | `1` (fastest) | `5` (a little more accurate, slower) |
| `vad` | `silero` | `energy` (old volume threshold) |

The Whisper model (about 250 MB for `small.en`) downloads once, on the first Live Meeting. After that, no internet is needed for speech.

### Choosing a faster model

`qwen2.5:7b` on the CPU is too slow for live answers. Pull one or more smaller models:

```powershell
ollama pull qwen2.5:3b
ollama pull qwen3:4b
ollama pull phi4-mini
```

**⚙ Settings → Model** is a dropdown of every model in `ollama list`, smallest (fastest) first. Press **↻** to reload it.
- **⚡ Auto** (the default) uses the fastest model you have pulled. The status dot tooltip shows which one, for example `Auto → qwen2.5:3b`.
- **Pick a model** to use that one instead. If it isn't pulled any more, interlyQ uses the fastest installed model instead of failing.
- **qwen3** models normally "think" before answering. interlyQ switches that off (`think: false`) and hides any leftover thinking text, so answers start straight away.
- **Upgrading.** If your saved model was the old default `qwen2.5:7b`, it changes to Auto. A model you chose yourself is kept.

**A new question starts at once.** When a new question interrupts an answer (⏭), interlyQ closes that request, and Ollama stops working on it immediately, even if it hasn't written a word yet. Before, the old answer kept running and the next one waited behind it, which left empty answer boxes on slower PCs.

**⚡ CPU fast mode** (on by default with Ollama; switch it with **🎓 → ⚡ CPU fast mode**). For PCs without a GPU:
- Sends about 420 tokens per question instead of about 1150: a short system prompt, your tabs clipped, the single best example, the last 200 characters of the transcript and only the previous question and answer.
- Answers are 2–3 sentences (at most 60 words, 110 tokens), in the same spoken style.
- On a PC that reads 37 tokens/s and writes 5 tokens/s, the first word comes in about 5–11 s and the full answer in about 25 s, instead of 31 s and 75 s.
- It's off automatically with Groq or NIM, which are fast anyway. Turn it off for longer answers if you have a GPU.

**Small GPUs are skipped.** An NVIDIA card with under 4 GB of memory (GT 710, GT 730, GT 1030…) is slower than the CPU. Ollama would still put part of the model on it (`ollama ps` shows e.g. `69%/31% CPU/GPU`), which makes every word wait for the card. interlyQ detects such a card with `nvidia-smi` and runs the model fully on the CPU instead (`num_gpu: 0`); the choice is written to `logs\interlyq.log`. To override, set `"ollama_gpu"` in `config.json`: `"cpu"` (always CPU) or `"gpu"` (let Ollama decide). A GPU with 6 GB or more (e.g. an RTX 3050 or better) makes local answers as smooth as on a Mac.

**Tuned for CPUs.**
- Live answers are capped at about 150 words (230 tokens), and only the last 600 characters of the transcript are sent.
- Whisper uses a quarter of the CPU cores (2 to 4), so most of the CPU is left for Ollama. Change this with `"cpu_threads"` under `stt`.
- When the speaker repeats the same question, or it's transcribed twice, the answer already in progress keeps going instead of restarting.
- If the model fails or times out, the error shows in the answer box straight away. interlyQ no longer quietly asks the same slow model a second time.

To compare models on your PC, use the benchmark below.

### Benchmark mode

Measures, on recorded audio (no loopback, so every run is the same):
- time from end of speech to the first word on the overlay
- speech-to-text error rate
- question detection accuracy
- time to the full answer

1. Put `name.wav` files (16-bit PCM) in `bench\clips`. Optionally add `name.txt` with the exact words. A clip is a question when its `.txt` ends with `?` or its name starts with `q_`.
2. Run it in the interlyQ-win folder (`pip install jiwer` adds the error rate):
   ```powershell
   venv\Scripts\python.exe bench\run_bench.py --wav-dir bench\clips
   venv\Scripts\python.exe bench\run_bench.py --wav-dir bench\clips --model qwen2.5:3b --whisper-model base.en
   ```
3. Each run saves a JSON file in `bench\results\`. Compare them and choose your defaults from the numbers.

## Live Meeting setup template

This window opens every time Live Meeting starts (🎙 button, shortcut, or on launch). What you type is the model's **memory for that meeting**. It's kept for next time, and empty tabs are skipped.

| Tab | What to type | Example |
|---|---|---|
| **Topic** | What the meeting is about | `Network team review of our SD-WAN rollout and branch connectivity.` |
| **Key terms** | Terms and acronyms, plus a `TERM = heard as` line for words that get misheard | `SD-WAN, MPLS, BGP, FortiGate, IPsec`<br>`SD-WAN = SSB Bank, SD VAN` |
| **Real-life examples** | Real projects: company · location · what was done, one per line | `Acme Logistics, Bengaluru: site-to-site VPN between HQ and the Pune warehouse on FortiGate, IPsec IKEv2` |
| **Roles & Responsibilities** | Your title, company, years and what you own | `Network Engineer, Acme Logistics (2023–now): SD-WAN for 12 branches, firewall policies, VPNs` |
| **My role** | One line on how you want to sound | `Hands-on network engineer who configured these systems.` |

**How answers sound.** Answers are spoken and natural, not definitions: a short opener, how it works in plain words, then a real example from your tabs. Asked *"How does a site-to-site VPN work?"*, it answers:

> ❓ How does a site-to-site VPN work?<br>
> Let me explain it the simple way. A site-to-site VPN joins two office networks over the internet through an encrypted tunnel… Recently at Acme Logistics in Bengaluru, we set this up between our HQ and the Pune warehouse on FortiGate…

- Examples come **only from what you typed**. interlyQ never invents a company, location, number or project. With no matching example, it gives a general one without claiming you did it.
- Questions about your own work (*"what do you do?"*, *"what was your role?"*) are answered from **Roles & Responsibilities** in the first person.
- Change the template mid-meeting with **🎓 → 🧭 Meeting setup…**

## Screen sharing

> **Tell people you use an AI assistant**, and follow your company's AI policy. Hiding an assistant during interviews or calls can break those rules.

**🙈 Hide from screen share** is **off** by default. When you switch it on (Windows 10 version 2004+), the window stays on top for you but is left out of screen shares and recordings. On older Windows versions, a black box appears in the share instead. Turn it on or off with **Ctrl+Shift+S** or **🎓 → 🙈 Hide from screen share**. Check once with a second device.

If you upgraded from an earlier version, your saved setting is kept.

## Instructor tools

| Tool | How |
|---|---|
| 📖 Teach Me | 🎓 → Teach Me mode, or type *"Teach me about BGP"* |
| 🃏 Flashcards | Type a topic (or leave it empty to use the recent chat), then 🎓 → Generate Flashcards |
| ❓ Quiz Me | Same as flashcards: 3–5 questions with feedback and a score |
| ⭐ Bookmarks | Click ☆ under any answer; 🎓 → View Bookmarks / Export Notes (.md) |
| 📊 Progress | ⚙ Settings shows how many questions and topics you've asked. It's a counter, not model training |

## Keyboard shortcuts

| Action | Keys |
|---|---|
| Send (Shift+Enter = new line) | Enter |
| Live Meeting on / off | Ctrl+L |
| Voice question (mic) | Ctrl+M |
| Hide from screen share on / off | Ctrl+Shift+S |
| Pin / unpin always on top | Ctrl+Shift+P |
| Hide / show window | Ctrl+Shift+H |
| Close settings / back | Esc |
| Quit | Ctrl+Q or Ctrl+W |

Ctrl+Shift+H works while interlyQ has focus. To bring a hidden window back, use the tray icon → **Show**, or install `pynput` in the venv (`venv\Scripts\pip install pynput`) for a system-wide hotkey.

## Optional: cloud models (Groq / NVIDIA NIM)

1. Get a free key at [console.groq.com/keys](https://console.groq.com/keys) or [build.nvidia.com](https://build.nvidia.com).
2. Go to **⚙ Settings → AI MODEL**, choose the provider and paste the key. You can also set it as an environment variable:
   ```powershell
   setx GROQ_API_KEY "your-key"        # or NVIDIA_API_KEY; open a new window afterwards
   ```
3. If the main provider fails, interlyQ automatically tries any other provider that has a key.

## Updating to a new version

Your settings (`config.json`, including the meeting setup template and `en-IN`) and the installed `venv` are kept in your folder. GitHub never contains them.

- **git:** `cd $HOME\interlyQ-win; git pull`
- **Download ZIP:** download the new zip, **Unblock** it, then copy only the changed files into your existing folder (choose **Replace**). Don't replace the whole folder, or you lose `config.json`.

Then double-click `run.bat`. If `requirements.txt` changed, it installs the new packages by itself.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Windows protected your PC" | **More info → Run anyway**, or unblock the zip before extracting (Step 3) |
| `run.bat` flashes and closes | Run `.\run.bat debug` in PowerShell inside the folder to see the error |
| "Python 3.10+ is required" | `winget install -e --id Python.Python.3.12`, then open a new window |
| `python` opens the Microsoft Store | Settings → Apps → Advanced app settings → App execution aliases → switch off python.exe / python3.exe |
| `pip install` fails building a package | Use Python 3.12 (wheels for every package exist). Delete `venv` and run `run.bat` again |
| "Ollama not detected" / red ● | Start **Ollama** from the Start menu. Check with `curl.exe http://127.0.0.1:11434` |
| "Model 'x' not found" | Choose **⚡ Auto** in ⚙ Settings → Model, or pull it (`ollama pull qwen2.5:3b`) and press ↻ |
| Nothing is heard from the call | The call must play on the **Windows default** playback device (Settings → System → Sound → Output). In Teams/Zoom, set the speaker to "Same as system". interlyQ follows default-device changes by itself (**🔊 Now listening: …**) |
| Stopped hearing after I plugged in a headset | It should switch within 2 seconds and show **🔊 Now listening**. If not, check `logs\interlyq.log`, then restart Live Meeting with Ctrl+L twice |
| First Live Meeting takes a minute to start | The Whisper model (~250 MB) is downloading once. Later starts take a few seconds |
| "Local speech-to-text could not load" | The model download was blocked (proxy). interlyQ falls back to Google. Retry on another network, or set `"stt": {"engine": "google"}` |
| Speech-to-text is slow | Set `"whisper_model": "base.en"` (or `distil-small.en`) under `stt` in `config.json` |
| Music or a chime starts a "sentence" | Keep `"vad": "silero"` under `stt` (the default) |
| It answers my own voice | Tick **🎓 → 🔊 Meeting hears speakers, not my mic**. Also check that **Listen to this device** is off for your mic (Sound settings → More sound settings → Recording → mic → Properties → Listen) |
| "Could not listen to the speakers" | Make sure a playback device is enabled in Sound settings, then restart Live Meeting |
| Technical words still misheard | Add them to the **Key terms** tab, plus a `TERM = heard as` line; use `"speech_language": "en-IN"` if it fits your accent |
| Answers are off-topic | Write a fuller **Topic** tab (systems, product names) |
| Answers sound like definitions / no example | Add your projects to **Real-life examples** and **Roles & Responsibilities** |
| The example doesn't match the question | Add more examples, one per line, each naming the technology used |
| First answer is slow | The model is loading into memory. interlyQ preloads it when Live Meeting starts and keeps it loaded for 30 minutes |
| Answers are slow on a laptop | Plug in the charger, and pull a small model (`ollama pull qwen2.5:3b`). With **⚡ Auto** it's used by itself |
| Mac is smooth, Windows is slow | On Apple Silicon, Ollama uses the built-in GPU and fast shared memory. On Windows it only uses an NVIDIA (or supported AMD) GPU; with built-in graphics or a small card it runs on the CPU. Check with `ollama ps` while answering |
| How fast is my model? | While an answer is being prepared, the bar shows **⏳ model is preparing the answer · N s**. After each answer, `logs\interlyq.log` records the real speed, for example `prompt 820 tok in 41.0s (20 tok/s), answer 180 tok in 30.0s (6.0 tok/s)`. For live use you want the first word within about 10 s |
| Question shows but the answer box stays empty | The model is too slow to start before the next question. Pull `qwen2.5:3b`, `qwen3:4b` or `phi4-mini` and keep **⚡ Auto**. Check speed with `ollama run qwen2.5:3b --verbose "hi"`: aim for over 10 tokens/s |
| "Speech service unavailable" | Only with Google speech-to-text: it needs internet (a company proxy can block it). Install local Whisper (Setup check) to avoid it |
| Anything else went wrong | Open `logs\interlyq.log` in the interlyQ-win folder: errors are written there (3 files of 1 MB, rotated) |
| The window shows in screen share | Press Ctrl+Shift+S to switch hiding on. Needs Windows 10 version 2004 or newer |
| The window is behind a full-screen app | Press Ctrl+Shift+P twice (unpin, then pin). Exclusive full-screen games always cover it |
| Window is off-screen | Close interlyQ, then delete the `window` block in `config.json` |
| Start over from scratch | Delete the `venv` folder and `config.json`, then double-click `run.bat` |

## Privacy

- **Local by default.** With Ollama and local Whisper, meeting audio, questions and answers never leave your PC. Internet is only needed to install and for the one-time model downloads.
- **Google speech-to-text** is used only if you choose it (`"engine": "google"`) or local Whisper isn't installed. Then short audio clips are sent to Google.
- **Your data stays out of git.** `config.json` (API keys), `interlyq_memory.db`, `data/*.json`, `logs/` and `bench/clips`/`bench/results` are in `.gitignore`.
- **Be fair.** Tell people when you use an assistant in meetings, and follow your company's AI policy.

## Project layout

```
interlyQ-win/
├── run.bat                 # double-click launcher (venv, packages, Ollama)
├── main.py                 # app entry point
├── core/                   # ai_engine, audio_manager, system_audio (WASAPI capture, follows device changes),
│                           # stt (local Whisper + Silero VAD), examples_index (FTS5 example picker),
│                           # requirements_check, question_extractor, instructor, memory, config
├── ui/                     # glass window, native.py (topmost + share-hide), setup_check, chat, settings…
├── bench/run_bench.py      # benchmark: WAV clips -> speech-to-text -> question -> model timings
├── logs/                   # interlyq.log (created on first run, not in git)
├── assets/                 # logo, banner, icons
└── tests/                  # venv\Scripts\python -m unittest discover -s tests
```

## License

[MIT](LICENSE) © 2026 **Girish HB**. Built with [PySide6](https://doc.qt.io/qtforpython-6/) (LGPL) and [Ollama](https://ollama.com).
