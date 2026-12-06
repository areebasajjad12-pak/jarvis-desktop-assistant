import io
import subprocess
import wave
import numpy as np
import pyttsx3
import sounddevice as sd
from google import genai
from google.genai import types

client = genai.Client()
tts = pyttsx3.init()

# --- PC Control Tools (Gemini can call these automatically) ---
def open_app(app_name: str) -> str:
    """Opens a Windows desktop app like notepad, calculator, vscode, explorer, or whatsapp."""
    apps = {
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "vscode": "code",
        "explorer": "explorer.exe",
        "whatsapp": "start whatsapp:",  # Launches the Windows WhatsApp Desktop app
    }
    cmd = apps.get(app_name.lower())
    if not cmd:
        return f"I don't have a shortcut for {app_name} yet."
    subprocess.Popen(cmd, shell=True)
    return f"Opened {app_name}."

def open_chrome(account: str = "main", url: str = "") -> str:
    """Opens Google Chrome using a specific account/profile (e.g., 'main' or 'other') and an optional URL."""
    # Update these folder names to match what you saw in chrome://version
    profiles = {
        "main": "Default",
        "other": "Profile 1",
    }
    profile_dir = profiles.get(account.lower(), "Default")
    cmd = f'start chrome --profile-directory="{profile_dir}" {url}'.strip()
    subprocess.Popen(cmd, shell=True)
    return f"Opened Chrome with the {account} account."

def record_audio(seconds=5, sample_rate=16000) -> bytes:
    print(f"\nListening for {seconds} seconds... speak now!")
    audio = sd.rec(int(seconds * sample_rate), samplerate=sample_rate, channels=1, dtype="int16")
    sd.wait()
    print("Thinking...")

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()

def speak(text: str):
    print(f"Gemini: {text}")
    tts.say(text)
    tts.runAndWait()

print("Assistant ready! Press ENTER to talk (or Ctrl+C to quit).")
while True:
    input("\n[Press ENTER to speak]")
    wav_bytes = record_audio(seconds=5)

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            "Listen to the user's audio and respond concisely in 1-2 sentences. Use tools if they ask to open an app.",
        ],
        config=types.GenerateContentConfig(
            tools=[open_app, open_chrome],
            system_instruction="You are a concise, helpful desktop voice assistant on Windows. Always use your tools when asked to open apps, websites, or Chrome accounts.",
        ),
    )

    if response.text:
        speak(response.text)