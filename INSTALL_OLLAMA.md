# Installing Ollama on Windows

> interlyQ does **not** ship a model. Install Ollama and download a model once (about 2–5 GB).
> Works on Windows 10 and 11, 64-bit. NVIDIA and AMD GPUs are used automatically; CPU-only works too, just slower.

## Option 1: Installer (recommended)

1. Download **OllamaSetup.exe** from https://ollama.com/download/windows
2. Run it. Ollama starts in the background (🦙 in the taskbar tray) and starts with Windows.

## Option 2: winget

```powershell
winget install -e --id Ollama.Ollama
```

## Download the model

Open a **new** PowerShell window, so `ollama` is on the PATH:

```powershell
ollama pull qwen2.5:7b
```

Model page: https://ollama.com/library/qwen2.5

## Check it

```powershell
ollama list                          # should show qwen2.5:7b
curl.exe http://localhost:11434      # should print "Ollama is running"
```

You don't need to keep `ollama run …` open. interlyQ talks to the background service directly. If you opened a chat, leave it with `/bye`.

## Which model for your PC?

| PC memory (RAM / GPU) | Pull | Size | Notes |
|---|---|---|---|
| 8 GB RAM, no GPU | `qwen2.5:3b` | ~1.9 GB | Fast; leaves memory for Teams/Zoom |
| **16 GB RAM, or a GPU with 6 GB+** | **`qwen2.5:7b`** (default) | ~4.7 GB | Best balance of speed and quality |
| 32 GB RAM, or a GPU with 12 GB+ | `qwen2.5:14b` | ~9 GB | Richer lessons and quizzes |

If you use a different model, choose the same name in **⚙ Settings → AI MODEL**. It must match `ollama list` exactly.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ollama` is not recognized | Open a new PowerShell window, or sign out and back in once after installing |
| `model not found` | `ollama pull qwen2.5:7b` |
| Connection refused | Start **Ollama** from the Start menu (🦙 appears in the tray) |
| Slow answers on a laptop | Use `qwen2.5:3b`, and plug in the charger (Windows slows down the CPU and GPU on battery) |
