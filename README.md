# Hiyori — your local anime companion

Hiyori is a fully local, voice-enabled anime companion who lives on your Windows desktop. She talks with a natural voice,
chats with you by text, remembers you, reacts with anime-style expressions, and runs entirely on your own laptop.
Nothing is sent to the cloud.

![her](docs/preview-talking.png)

## Starting her

Double-click **Hiyori** on your desktop (or in the Start menu). You can also run `Start Hiyori.vbs` in this folder.

The first launch opens a short setup wizard: your name, her personality and her voice.
After that she sits in the bottom-right corner of your screen, above your other windows.

> Plug in your laptop for the best experience. On battery, Windows throttles the RTX 3050 heavily and replies get slower.

## Talking to her

| How | What to do |
|---|---|
| **Type** | Start typing while her window is focused, or press **Ctrl+Alt+C**. Press Enter to send. |

Things to try:
- "Remind me in 20 minutes to stretch" / "Set a timer for 5 minutes" / "Remind me at 7:30 pm to call mom"
- "My name is …" / "Call me …" (she will use it from then on)
- Tell her about your day, your hobbies, your exams. She remembers important things and brings them up later.

## Interacting

- **Rub her head** (click and wiggle on her head) to give headpats. She closes her eyes, blushes, and hearts pop up.
- **Click** her to poke her (head, cheek or body react differently).
- **Drag her body** to move her anywhere on the screen.
- **Ctrl + mouse wheel** over her to make her bigger or smaller.
- **Right-click** her for the menu: view (close-up / upper body / full body), always-on-top, settings, hide, quit.
- She follows your mouse cursor with her eyes and head, anywhere on the screen.
- Clicks on the empty parts of her window go through to whatever is behind it.

### Hotkeys
| Keys | Action |
|---|---|
| Ctrl+Alt+W | Show / hide her |
| Ctrl+Alt+C | Open the chat box |
| Ctrl+Alt+X | Stop talking |

## What makes her feel alive

- **Lip sync from real phoneme timings**: the voice engine reports exactly when each sound is spoken, so her mouth
  forms A / I / U / E / O shapes in time with the audio, scaled by the loudness envelope.
- **14 blended expressions** (happy, laugh, excited, love, shy, sad, worried, surprised, angry, pout, smug, thinking,
  sleepy, neutral). The language model tags each sentence with an emotion, so her face changes mid-reply.
- **Anime emotion symbols**: floating hearts, anger veins, sweat drops, "!" and "?" marks, sparkles, gloom lines, zzz.
- **Procedural life**: natural blinking with occasional double blinks, eye saccades, breathing, gaze that follows your
  cursor, head bobs on stressed syllables, nods, head tilts on questions, laughing shakes, and Live2D hair and cloth physics.
- **Karaoke subtitles** in the speech bubble, revealed word by word as she says them.
- **Her own initiative**: she greets you when you start the app, welcomes you back after you've been away, starts small
  talk when it's been quiet for a while, nudges you to sleep late at night, delivers reminders, and dozes off when you
  leave the computer (and wakes up when you come back).
- **Long-term memory**: after conversations she quietly writes down facts about you (job, exams, pets, likes) and
  keeps a diary of past conversations. You can view, edit, add or delete memories in Settings → Memories.
- **Relationship**: an affection level that grows as you spend time together.

## Settings

Right-click her → Settings (or the gear button). You can change her personality
(sweet, tsundere, kuudere, genki, dandere, onee-san), relationship, extra persona details, voice,
the language model, how talkative she is, and more. Settings → Brain → "Where she runs" shows what runs on the
GPU and what on the CPU.

**Her voice**: she speaks English. By default she uses "Young Heart", a young anime-girl voice: Kokoro's most natural English voice
re-voiced to ~300 Hz with a smaller vocal tract and livelier intonation (anime little-sister voices sit around
290–330 Hz; adult voices near 200 Hz). Settings → Voice has more young presets (Sweet, Bright, Genki, Soft imouto),
a two-voice mixer, and sliders for pitch, youthful tone and expressiveness, each with a ▶ Play button.

## How it works (all local)

| Part | Technology | Runs on |
|---|---|---|
| Brain | Qwen3.5-4B MiniFantasy (default) or Ministral 3 3B (optional), Q4_K_M via llama.cpp server, 2 slots x 8K context | RTX 3050 (~3.3 GB VRAM) |
| Voice | Kokoro-82M (timestamped ONNX) with phoneme timings, re-voiced with Praat PSOLA for the anime tone | CPU (8 threads) |
| Body | Live2D Cubism model (Hiyori) with PixiJS + pixi-live2d-display and a custom animation director | GPU (integrated) |
| App | Electron 45 desktop shell + Python FastAPI backend over a local WebSocket | — |

Typical speed on this laptop: first spoken words about 0.7–1.5 s after you send a message (on AC power it's faster).

## Folder layout

```
app/          Electron shell (main.js) and the web UI in app/renderer (Live2D, animation, chat, settings)
backend/      Python backend: conversation engine, persona, memory, voice, scheduler
models/       AI models (LLM, Kokoro)   <- downloaded by setup
runtime/      llama.cpp CUDA binaries   <- downloaded by setup
assets/live2d Hiyori's Live2D model     <- downloaded by setup
data/         your settings, memories (memory.sqlite3) and logs
scripts/      setup, downloads, shortcuts, benchmarks and tests
```

## Reinstalling / moving to another PC

1. Install Python 3.11 and Node.js (LTS).
2. Run `setup.bat`. It creates the Python environment, installs Electron, downloads the models (~4 GB) and creates shortcuts.
   To also get the optional Ministral 3 3B model, run `.venv\Scripts\python.exe scripts\download_models.py --all`.

Your memories live in `data/`. Copy that folder to keep her memories when moving.

## Troubleshooting

- **She doesn't start / "could not wake up"**: check `data/logs/backend.log` and `data/logs/llama-server.log`.
  Close other GPU-heavy apps (games) since the brain needs ~3.3 GB of the RTX 3050's 4 GB.
- **Slow replies**: plug in the charger. You can also switch Settings → Brain to Ministral 3 3B (smaller, optional download) or lower the context size.
- **Window lost off-screen**: tray icon → Reset position.

## Credits & licenses

- Live2D sample model (Hiyori Momose) and Cubism Core © Live2D Inc. They are downloaded from Live2D's official
  sources and used under the Live2D Free Material License / Proprietary Software License, which allow personal use.
  Don't redistribute them commercially.
- Ministral 3 (Mistral AI, Apache 2.0), Qwen3.5 (Alibaba, Apache 2.0) with the MiniFantasy fine-tune (Nubinu), llama.cpp (MIT), Kokoro-82M (Apache 2.0),
  kokoro-onnx (MIT),
  PixiJS (MIT), pixi-live2d-display (MIT), Electron (MIT), Nunito font (OFL), Praat via Parselmouth (GPL-3.0).
