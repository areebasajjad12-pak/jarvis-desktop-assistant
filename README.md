# Jarvis — $0 Windows Voice & Vision Desktop Assistant

A lightweight, open-source AI desktop assistant for Windows built with Python, local wake-word detection (`openwakeword`), and the Google Gemini API. Designed to run at **$0 cost** with real-time screen analysis, visual desktop overlays, browser/window automation, and local persistent memory.

---

## Key Features

- **Offline Wake Word:** Listens locally for **"Hey Jarvis"** using `openwakeword` with zero API usage while standing by.
- **Adaptive Noise-Gated Voice Input:** Automatically calibrates ambient room noise and captures natural speech in English, Roman Urdu, or Punjabi.
- **Live Screen Vision (`inspect_screen`):** Captures your desktop on demand, lights up a glowing cyan border around all four screen edges in Vision Mode, and answers questions about what is on your display.
- **Visual Desktop Overlays:**
  - **Top-Center Status Pill:** Translucent floating pill showing live states (`INPUT`, `HEARING`, `THINKING`, `VISION`, `ACTION`, `MEMORY`).
  - **Virtual `JARVIS` Cursor:** A secondary click-through pointer labeled `JARVIS` that glides across the screen to show where the assistant is clicking, typing, or switching tabs without hijacking your real mouse.
- **Windows & Chrome Automation:**
  - Opens apps (`VS Code`, `Notepad`, `Calculator`, `Explorer`, `WhatsApp`, `Gemini`, `Gmail`) and focuses existing workspaces instead of spawning duplicate windows.
  - Reads Chrome's `Local State` to launch specific saved Gmail profiles.
  - Switches open Chrome tabs by name or index, focuses chat boxes, pastes text safely without auto-sending, and submits only when you say *"send it"*.
  - Controls exact system volume (`0–100%`) and media playback.
- **Local Identity & Long-Term Memory:** Loads personal context from `about_me.txt` and saves persistent facts to `memory.json` across sessions.

---

## Tech Stack

- **Language:** Python 3.14
- **AI & Voice:** `google-genai` (`gemini-3.5-flash-lite`), `openwakeword`, `edge-tts`, `sounddevice`, `numpy`
- **Desktop Automation & UI:** `tkinter`, `pyautogui`, `pygetwindow`, `pyperclip`, `pycaw`

---

## Setup & Installation

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/](https://github.com/)<your-username>/jarvis-desktop-assistant.git
   cd jarvis-desktop-assistant