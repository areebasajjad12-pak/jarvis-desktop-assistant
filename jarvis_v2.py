import asyncio
import ctypes
from datetime import datetime
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import wave

from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize
import edge_tts
from google import genai
from google.genai import types
import numpy as np
import openwakeword
from openwakeword.model import Model
import pyautogui
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
import pygetwindow as gw
import pyperclip
import sounddevice as sd

# --- Setup (Fast HTTPS API — Zero WebSockets, Zero 1011 Errors) ---
client = genai.Client()
MODEL_ID = "gemini-3.5-flash-lite"
NEURAL_VOICE = "en-US-AndrewNeural"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ABOUT_ME_PATH = os.path.join(BASE_DIR, "about_me.txt")
MEMORY_PATH = os.path.join(BASE_DIR, "memory.json")

pyautogui.PAUSE = 0.02
session_active = False
noise_floor_rms = 320.0  # Continuously adapted in background (zero startup delay)

openwakeword.utils.download_models(["hey_jarvis"])
oww_model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")


# --- Profile & Persistent Memory Helpers ($0 Local Storage) ---
def load_about_me() -> str:
    if os.path.exists(ABOUT_ME_PATH):
        try:
            with open(ABOUT_ME_PATH, "r", encoding="utf-8") as f:
                return f.read().strip()[:2500]
        except Exception as e:
            print(f"[about_me.txt read note] {e}")
    return "User is Areeba Sajjad (Reebi), BSCS student building Python and Android projects."


def load_memories() -> list[dict]:
    if os.path.exists(MEMORY_PATH):
        try:
            with open(MEMORY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception as e:
            print(f"[memory.json read note] {e}")
    return []


def save_memory(fact: str) -> str:
    """Saves an important fact, preference, or task update into local memory.json so Jarvis remembers it permanently."""
    memories = load_memories()
    clean_fact = fact.strip()
    if not clean_fact:
        return "Nothing to save."
    if any(m.get("fact", "").lower() == clean_fact.lower() for m in memories):
        return f"Already remembered: {clean_fact}"
    memories.append({
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "fact": clean_fact,
    })
    memories = memories[-50:]
    with open(MEMORY_PATH, "w", encoding="utf-8") as f:
        json.dump(memories, f, indent=2, ensure_ascii=False)
    print(f"[Memory saved] {clean_fact}")
    show_popup(f"Remembered: {clean_fact}", status_tag="MEMORY")
    return f"Saved to long-term memory: {clean_fact}"


def build_system_instruction() -> str:
    about_text = load_about_me()
    memories = load_memories()
    memory_block = (
        "\n".join(f"- [{m['timestamp']}] {m['fact']}" for m in memories[-15:])
        if memories
        else "- None yet."
    )
    return (
        "You are Jarvis, Reebi's warm, witty, collaborative AI partner on Windows.\n"
        "ALWAYS respond strictly in clear, natural English—even if you hear background Urdu/Punjabi or accented English. Never reply in Urdu, Hindi, or Roman Urdu.\n"
        "NEVER reply with just 'Done' or one-word robotic confirmations. Talk naturally like a sharp peer—confirm specifically what you did or what you see in 1-3 natural sentences without markdown symbols.\n\n"
        f"=== PROFILE ===\n{about_text}\n\n"
        f"=== MEMORY ===\n{memory_block}\n\n"
        "=== ACTION RULES ===\n"
        "1. Always execute the matching tool BEFORE replying.\n"
        "2. When she says 'remember that...', call save_memory(fact=...).\n"
        "3. If she asks to open Chrome with a specific Gmail account or profile, call list_chrome_accounts (if unsure) or open_chrome(account=..., url='https://mail.google.com').\n"
        "4. For 'type in Gemini that X', call switch_tab('Gemini') first, wait for it to succeed, and then call type_text('X').\n"
        "5. If she asks to clear, delete, or wipe the text in the input box, ALWAYS call clear_text() first.\n"
        "6. NEVER press Enter automatically when typing; only call send_message when she explicitly says 'send' or 'send it'.\n"
        "7. ONLY call stop_listening when she explicitly says 'cut' or 'stop listening'."
    )


# --- Main Tk Root & Top-Center Rounded Pill UI ---
root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True)
root.attributes("-alpha", 0.94)

TRANSPARENT_KEY = "#010203"
BG_PILL = "#1c1e26"
BORDER_PILL = "#7aa2f7"
root.configure(bg=TRANSPARENT_KEY)
root.wm_attributes("-transparentcolor", TRANSPARENT_KEY)

canvas = tk.Canvas(root, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0)
canvas.pack()

screen_w = root.winfo_screenwidth()
screen_h = root.winfo_screenheight()


def make_window_clickthrough(win: tk.Toplevel):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
    except Exception as e:
        print(f"[Click-through note] {e}")


# --- Screen-Edge Glow Overlay ---
edge_windows: list[tk.Toplevel] = []
EDGE_THICKNESS = 6


def _init_screen_edges():
    geometries = [
        f"{screen_w}x{EDGE_THICKNESS}+0+0",
        f"{screen_w}x{EDGE_THICKNESS}+0+{screen_h - EDGE_THICKNESS}",
        f"{EDGE_THICKNESS}x{screen_h}+0+0",
        f"{EDGE_THICKNESS}x{screen_h}+{screen_w - EDGE_THICKNESS}+0",
    ]
    for geo in geometries:
        w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.85)
        w.configure(bg="#7aa2f7")
        w.geometry(geo)
        make_window_clickthrough(w)
        w.withdraw()
        edge_windows.append(w)


_init_screen_edges()


def set_screen_glow(active: bool, color: str = "#38bdf8"):
    def _apply():
        for w in edge_windows:
            if active:
                w.configure(bg=color)
                w.deiconify()
                w.lift()
            else:
                w.withdraw()
    root.after(0, _apply)


# --- Second Virtual "JARVIS" Cursor Overlay (Non-Blocking Animation) ---
jarvis_cursor_win = tk.Toplevel(root)
jarvis_cursor_win.overrideredirect(True)
jarvis_cursor_win.attributes("-topmost", True)
jarvis_cursor_win.attributes("-alpha", 0.96)
jarvis_cursor_win.configure(bg=TRANSPARENT_KEY)
jarvis_cursor_win.wm_attributes("-transparentcolor", TRANSPARENT_KEY)

cursor_canvas = tk.Canvas(
    jarvis_cursor_win, width=220, height=56, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0
)
cursor_canvas.pack()
make_window_clickthrough(jarvis_cursor_win)
jarvis_cursor_win.withdraw()

jarvis_cursor_pos = [screen_w // 2, screen_h // 2]
_cursor_anim_id = 0


def _draw_jarvis_cursor(label: str = "JARVIS", accent: str = "#38bdf8", clicking: bool = False):
    cursor_canvas.delete("all")
    if clicking:
        cursor_canvas.create_oval(2, 2, 26, 26, outline="#f7768e", width=2)
    arrow_pts = [4, 4, 4, 24, 10, 19, 15, 28, 18, 26, 13, 17, 21, 17]
    cursor_canvas.create_polygon(arrow_pts, fill=accent, outline="#0f172a", width=1)
    tag_text = f"JARVIS • {label}" if label and label != "JARVIS" else "JARVIS"
    txt_id = cursor_canvas.create_text(
        30, 15, text=tag_text, fill="#ffffff", font=("Segoe UI", 9, "bold"), anchor="w"
    )
    bbox = cursor_canvas.bbox(txt_id)
    box_w = (bbox[2] - bbox[0] + 16) if bbox else 72
    cursor_canvas.create_rectangle(
        22, 5, 22 + box_w, 25, fill="#1e293b", outline=accent, width=2
    )
    cursor_canvas.tag_raise(txt_id)


def move_jarvis_cursor_async(
    target_x: int,
    target_y: int,
    label: str = "JARVIS",
    accent: str = "#38bdf8",
    click_effect: bool = False,
    auto_hide_after: float = 1.0,
):
    """Glides the JARVIS cursor smoothly in a background thread so tools execute with zero lag."""
    global _cursor_anim_id
    _cursor_anim_id += 1
    my_id = _cursor_anim_id

    def _run():
        start_x, start_y = jarvis_cursor_pos
        steps = 12
        for i in range(1, steps + 1):
            if _cursor_anim_id != my_id:
                return
            t = i / steps
            ease = 1 - (1 - t) ** 3
            cur_x = int(start_x + (target_x - start_x) * ease)
            cur_y = int(start_y + (target_y - start_y) * ease)
            is_end = i == steps

            def _step(x=cur_x, y=cur_y, end=is_end):
                _draw_jarvis_cursor(label=label, accent=accent, clicking=(click_effect and end))
                jarvis_cursor_win.geometry(f"220x56+{max(0, x - 4)}+{max(0, y - 4)}")
                jarvis_cursor_win.deiconify()
                jarvis_cursor_win.lift()

            root.after(0, _step)
            time.sleep(0.015)

        jarvis_cursor_pos[0] = target_x
        jarvis_cursor_pos[1] = target_y
        if auto_hide_after > 0:
            time.sleep(auto_hide_after)
            if _cursor_anim_id == my_id:
                root.after(0, jarvis_cursor_win.withdraw)
                set_screen_glow(False)

    threading.Thread(target=_run, daemon=True).start()


# --- Top-Center Pill Drawing ---
def draw_rounded_pill(w: int, h: int, r: int, fill: str, outline: str):
    canvas.delete("pill")
    points = [
        r, 1, w - r, 1, w - 1, 1, w - 1, r,
        w - 1, h - r, w - 1, h - 1, w - r, h - 1, r, h - 1,
        1, h - 1, 1, h - r, 1, r, 1, 1,
    ]
    canvas.create_polygon(
        points, smooth=True, fill=fill, outline=outline, width=2, tags="pill"
    )


def render_pill(text: str, status_tag: str = "JARVIS"):
    canvas.delete("all")
    padding_x, padding_y, max_text_w = 24, 14, 640

    badge_id = canvas.create_text(
        padding_x, padding_y, text=status_tag, fill="#bb9af7",
        font=("Segoe UI", 11, "bold"), anchor="nw"
    )
    badge_bbox = canvas.bbox(badge_id)
    badge_w = (badge_bbox[2] - badge_bbox[0]) if badge_bbox else 60

    text_x = padding_x + badge_w + 16
    text_id = canvas.create_text(
        text_x, padding_y, text=text, fill="#ffffff",
        font=("Segoe UI", 11), width=max_text_w, anchor="nw"
    )
    text_bbox = canvas.bbox(text_id)
    text_w = (text_bbox[2] - text_bbox[0]) if text_bbox else 200
    text_h = (text_bbox[3] - text_bbox[1]) if text_bbox else 24

    pill_w = max(360, text_x + text_w + padding_x)
    pill_h = max(50, text_h + padding_y * 2)
    radius = min(24, pill_h // 2)

    canvas.config(width=pill_w, height=pill_h)
    draw_rounded_pill(pill_w, pill_h, radius, BG_PILL, BORDER_PILL)
    canvas.tag_raise(badge_id)
    canvas.tag_raise(text_id)

    pos_x = (screen_w - pill_w) // 2
    root.geometry(f"{pill_w}x{pill_h}+{pos_x}+16")


render_pill("Standing by...", status_tag="JARVIS")
root.withdraw()


def show_popup(text: str, status_tag: str = "JARVIS"):
    root.after(0, lambda: (render_pill(text, status_tag=status_tag), root.deiconify()))


def hide_popup():
    root.after(0, root.withdraw)


def focus_chrome():
    try:
        chrome_windows = [w for w in gw.getWindowsWithTitle("Google Chrome") if w.title]
        if not chrome_windows:
            return
        target = next(
            (w for w in chrome_windows if any(k in w.title for k in ("Claude", "Gemini", "Perplexity", "Gmail"))),
            chrome_windows[0],
        )
        if target.isMinimized:
            target.restore()
        target.activate()
        time.sleep(0.15)
    except Exception as e:
        print(f"[Window focus note] {e}")


def focus_vscode() -> bool:
    try:
        vscode_windows = [w for w in gw.getWindowsWithTitle("Visual Studio Code") if w.title]
        if not vscode_windows:
            return False
        target = next((w for w in vscode_windows if "jarvis" in w.title.lower()), vscode_windows[0])
        if target.isMinimized:
            target.restore()
        target.activate()
        time.sleep(0.15)
        return True
    except Exception as e:
        print(f"[VS Code focus note] {e}")
        return False


def get_chrome_profiles() -> dict[str, str]:
    mapping = {"main": "Default", "default": "Default"}
    local_state_path = os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "Google", "Chrome", "User Data", "Local State",
    )
    try:
        if os.path.exists(local_state_path):
            with open(local_state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            info_cache = data.get("profile", {}).get("info_cache", {})
            for folder_name, info in info_cache.items():
                disp_name = str(info.get("name", "")).lower().strip()
                user_email = str(info.get("user_name", "")).lower().strip()
                gaia_name = str(info.get("gaia_name", "")).lower().strip()
                if disp_name:
                    mapping[disp_name] = folder_name
                if user_email:
                    mapping[user_email] = folder_name
                    mapping[user_email.split("@")[0]] = folder_name
                if gaia_name:
                    mapping[gaia_name] = folder_name
    except Exception as e:
        print(f"[Chrome profile lookup note] {e}")
    return mapping


# --- PC Control Tools (Synchronized & Accurate) ---
def list_chrome_accounts() -> str:
    """Lists all available Chrome profiles and saved Gmail accounts on this PC."""
    profiles = get_chrome_profiles()
    unique_items = [f"{k} -> {v}" for k, v in profiles.items() if k not in ("main", "default")]
    return "Detected Chrome profiles: " + (", ".join(unique_items) if unique_items else "Default")


def open_app(app_name: str) -> str:
    """Opens or focuses a Windows desktop app or website like notepad, calculator, vscode, explorer, whatsapp, gmail, or gemini."""
    name = app_name.lower().strip()
    set_screen_glow(True, "#9ece6a")
    move_jarvis_cursor_async(screen_w // 2, screen_h // 2, label=f"OPENING {name.upper()}", accent="#9ece6a")
    if name in ("vscode", "vs code", "code"):
        if focus_vscode():
            return "Focused your existing Visual Studio Code window."
        subprocess.Popen("code -r .", shell=True)
        time.sleep(0.8)
        return "Opened Visual Studio Code."

    apps = {
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "explorer": "explorer.exe",
        "whatsapp": "start whatsapp:",
        "gemini": 'start "" chrome https://gemini.google.com',
        "gmail": 'start "" chrome https://mail.google.com',
    }
    cmd = apps.get(name)
    if not cmd:
        return f"I don't have a shortcut for {app_name} yet."
    subprocess.Popen(cmd, shell=True)
    time.sleep(0.65)
    return f"Opened {app_name}."


def open_chrome(account: str = "main", url: str = "") -> str:
    """Opens Google Chrome using any saved Gmail address, profile name, or 'main'/'other', plus an optional URL."""
    set_screen_glow(True, "#9ece6a")
    move_jarvis_cursor_async(screen_w // 2, screen_h // 2, label="LAUNCHING CHROME", accent="#9ece6a")
    profiles = get_chrome_profiles()
    query = account.lower().strip()
    profile_dir = profiles.get(query)
    if not profile_dir:
        for key, folder in profiles.items():
            if query in key:
                profile_dir = folder
                break
    if not profile_dir:
        profile_dir = "Profile 1" if query in ("other", "second", "2") else "Default"

    target_url = url.strip()
    if "gmail" in query and not target_url:
        target_url = "https://mail.google.com"

    cmd = f'start "" chrome --profile-directory="{profile_dir}" {target_url}'.strip()
    subprocess.Popen(cmd, shell=True)
    time.sleep(0.85)
    return f"Opened Google Chrome with profile '{profile_dir}' for {account}."


def switch_tab(tab: str) -> str:
    """Switches to any open Chrome tab by its name (e.g. 'Gemini', 'Gmail', 'YouTube') or tab number (1-8)."""
    set_screen_glow(True, "#7aa2f7")
    move_jarvis_cursor_async(260, 22, label=f"TAB: {tab}", accent="#7aa2f7", click_effect=True)
    tab = str(tab).strip()
    focus_chrome()
    time.sleep(0.15)

    if tab.isdigit() and 1 <= int(tab) <= 8:
        pyautogui.hotkey("ctrl", tab)
        time.sleep(0.15)
        return f"Switched to tab {tab}."

    target = tab.lower()
    seen_titles = set()
    for _ in range(12):
        active = gw.getActiveWindow()
        title = active.title if active else ""
        if target in title.lower():
            return f"Switched to the '{title}' tab."
        if title in seen_titles and len(seen_titles) > 1:
            break
        seen_titles.add(title)
        pyautogui.hotkey("ctrl", "tab")
        time.sleep(0.18)

    return f"Could not find an open Chrome tab matching '{tab}'."


def focus_chat_box() -> str:
    """Clicks the bottom-center chat input box."""
    chat_x = screen_w // 2
    chat_y = int(screen_h * 0.88)
    move_jarvis_cursor_async(chat_x, chat_y, label="CLICKING INPUT", accent="#7aa2f7", click_effect=True)
    pyautogui.click(chat_x, chat_y)
    time.sleep(0.1)
    return "Focused the chat box."


def type_text(text: str, focus_chat: bool = True, clear_first: bool = False) -> str:
    """Focuses Chrome, clicks the input box, and pastes text WITHOUT pressing Enter."""
    set_screen_glow(True, "#9ece6a")
    show_popup(f"Typing: {text}...", status_tag="ACTION")
    focus_chrome()
    if focus_chat:
        focus_chat_box()
    if clear_first:
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.press("backspace")
        time.sleep(0.05)
    move_jarvis_cursor_async(
        screen_w // 2, int(screen_h * 0.88), label="TYPING TEXT", accent="#9ece6a"
    )
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.12)
    show_popup("Typed. Say 'send it' to submit.", status_tag="WAITING")
    return f"Typed '{text}' into the chat box. Waiting for confirmation to send."


def clear_text(focus_chat: bool = True) -> str:
    """Focuses Chrome, clicks the chat input box, selects all text (Ctrl+A), and deletes it."""
    set_screen_glow(True, "#f7768e")
    show_popup("Clearing text...", status_tag="ACTION")
    focus_chrome()
    if focus_chat:
        focus_chat_box()
    move_jarvis_cursor_async(
        screen_w // 2, int(screen_h * 0.88), label="CLEARING TEXT", accent="#f7768e", click_effect=True
    )
    pyautogui.hotkey("ctrl", "a")
    time.sleep(0.08)
    pyautogui.press("backspace")
    time.sleep(0.08)
    show_popup("Cleared.", status_tag="DONE")
    return "Selected all text in the input box and cleared it."


def send_message() -> str:
    """Presses Enter to send the typed message."""
    set_screen_glow(True, "#9ece6a")
    move_jarvis_cursor_async(
        int(screen_w * 0.68), int(screen_h * 0.88), label="SENDING", accent="#9ece6a", click_effect=True
    )
    pyautogui.press("enter")
    time.sleep(0.1)
    show_popup("Message sent.", status_tag="DONE")
    return "Sent the message."


def control_window_or_tab(action: str) -> str:
    """Controls browser tabs and Windows app windows."""
    shortcuts = {
        "next_tab": ("ctrl", "tab"),
        "previous_tab": ("ctrl", "shift", "tab"),
        "new_tab": ("ctrl", "t"),
        "close_tab": ("ctrl", "w"),
        "switch_window": ("alt", "tab"),
        "minimize_all": ("win", "d"),
    }
    key_combo = shortcuts.get(action.lower().strip())
    if key_combo:
        pyautogui.hotkey(*key_combo)
        time.sleep(0.15)
        return f"Executed {action}."
    return f"Unknown action: {action}"


def control_volume_exact(percentage: int) -> str:
    """Sets Windows master system volume to an exact percentage (0 to 100)."""
    CoInitialize()
    try:
        devices = AudioUtilities.GetSpeakers()
        level = max(0.0, min(1.0, int(percentage) / 100.0))
        if hasattr(devices, "EndpointVolume"):
            devices.EndpointVolume.SetMasterVolumeLevelScalar(level, None)
        else:
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = interface.QueryInterface(IAudioEndpointVolume)
            volume.SetMasterVolumeLevelScalar(level, None)
        show_popup(f"Volume: {percentage}%", status_tag="SETTING")
        return f"Volume set to {percentage}%."
    except Exception as e:
        print(f"Volume error: {e}")
        return f"Could not adjust volume ({e})."
    finally:
        CoUninitialize()


def control_media(action: str) -> str:
    """Controls media playback and mute."""
    keys = {
        "mute": "volumemute",
        "play_pause": "playpause",
        "next_track": "nexttrack",
        "previous_track": "prevtrack",
    }
    key = keys.get(action.lower().strip())
    if key:
        pyautogui.press(key)
        return f"Executed {action}."
    return f"Unknown action: {action}"


def inspect_screen(question: str = "Describe what is currently visible.") -> str:
    """Lights up all 4 edges of the screen in Vision Mode and analyzes the display quickly."""
    hide_popup()
    root.after(0, jarvis_cursor_win.withdraw)
    time.sleep(0.06)
    screenshot = pyautogui.screenshot()

    set_screen_glow(True, "#00f0ff")
    show_popup("Scanning screen...", status_tag="VISION")

    screenshot.thumbnail((1024, 576))
    buf = io.BytesIO()
    screenshot.save(buf, format="JPEG", quality=75)
    jpeg_bytes = buf.getvalue()

    try:
        vision_resp = client.models.generate_content(
            model=MODEL_ID,
            contents=[
                types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                f"Answer concisely in 1-2 natural spoken sentences in English: {question}",
            ],
        )
        return vision_resp.text or "Could not analyze screen."
    except Exception as e:
        print(f"[Vision error] {e}")
        return "Vision service is temporarily busy."
    finally:
        set_screen_glow(False)


def stop_listening() -> str:
    """Ends the active session and puts Jarvis back to sleep when user says 'cut'."""
    global session_active
    session_active = False
    set_screen_glow(False)
    root.after(0, jarvis_cursor_win.withdraw)
    show_popup("Standing by.", status_tag="JARVIS")
    time.sleep(0.4)
    hide_popup()
    return "Standing by."


ALL_TOOLS = [
    save_memory,
    list_chrome_accounts,
    open_app,
    open_chrome,
    switch_tab,
    focus_chat_box,
    type_text,
    clear_text,
    send_message,
    control_window_or_tab,
    control_volume_exact,
    control_media,
    inspect_screen,
    stop_listening,
]

chat = client.chats.create(
    model=MODEL_ID,
    config=types.GenerateContentConfig(
        tools=ALL_TOOLS,
        system_instruction=build_system_instruction(),
    ),
)


# --- Ultra-Snappy Audio Recording & Natural Neural Speech ---
def boost_audio(audio_array: np.ndarray, gain: float = 2.2) -> np.ndarray:
    return np.clip(audio_array.astype(np.float32) * gain, -32768, 32767).astype(np.int16)


def record_until_pause(
    sample_rate: int = 16000,
    silence_duration: float = 0.9,
    max_record_seconds: float = 60.0,
    idle_timeout: float = 14.0,
) -> np.ndarray | None:
    """
    Zero-delay start using adaptive background noise floor + snappy 0.9s end-of-speech cutoff.
    """
    global noise_floor_rms
    block_size = 1600  # 100ms
    frames: list[np.ndarray] = []
    speech_started = False
    silent_blocks = 0
    idle_blocks = 0

    max_silent_blocks = max(6, int(silence_duration / 0.1))
    max_total_blocks = int(max_record_seconds / 0.1)
    max_idle_blocks = int(idle_timeout / 0.1)

    show_popup("Listening...", status_tag="INPUT")

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", blocksize=block_size) as stream:
        while session_active:
            chunk, _ = stream.read(block_size)
            boosted = boost_audio(chunk.flatten())
            rms = float(np.sqrt(np.mean(boosted.astype(np.float32) ** 2)))
            threshold = max(620.0, min(2500.0, noise_floor_rms * 2.2))

            if not speech_started:
                if rms >= threshold:
                    speech_started = True
                    frames.append(boosted)
                    show_popup("Hearing you...", status_tag="HEARING")
                else:
                    noise_floor_rms = 0.85 * noise_floor_rms + 0.15 * rms
                    idle_blocks += 1
                    if idle_blocks >= max_idle_blocks:
                        return None
            else:
                frames.append(boosted)
                if rms < threshold:
                    silent_blocks += 1
                    if silent_blocks >= max_silent_blocks:
                        break
                else:
                    silent_blocks = 0
                if len(frames) >= max_total_blocks:
                    break

    if not frames:
        return None
    full_audio = np.concatenate(frames)
    return full_audio[::2]  # 8kHz downsample for 2x faster upload


def audio_to_wav_bytes(audio: np.ndarray, sample_rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()


def clean_for_speech(text: str) -> str:
    text = re.sub(r"[*`_#]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


async def _generate_neural_audio(text: str, out_path: str):
    communicate = edge_tts.Communicate(text, NEURAL_VOICE, rate="+18%")
    await communicate.save(out_path)


def _play_mp3_windows(mp3_path: str):
    winmm = ctypes.windll.winmm
    alias = f"jarvis_tts_{int(time.time() * 1000)}"
    winmm.mciSendStringW(f'open "{mp3_path}" type mpegvideo alias {alias}', None, 0, None)
    winmm.mciSendStringW(f"play {alias} wait", None, 0, None)
    winmm.mciSendStringW(f"close {alias}", None, 0, None)


def _speak_local_fallback(text: str):
    import pyttsx3
    CoInitialize()
    try:
        engine = pyttsx3.init()
        engine.setProperty("rate", 190)
        engine.say(text)
        engine.runAndWait()
        engine.stop()
        del engine
    finally:
        CoUninitialize()


def speak(text: str):
    display_text = text.strip()
    spoken_text = clean_for_speech(display_text)
    print(f"Jarvis: {display_text}")
    show_popup(display_text, status_tag="JARVIS")

    tmp_mp3 = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
            tmp_mp3 = f.name
        asyncio.run(_generate_neural_audio(spoken_text, tmp_mp3))
        _play_mp3_windows(tmp_mp3)
    except Exception as e:
        print(f"[Neural TTS fallback] {e}")
        _speak_local_fallback(spoken_text)
    finally:
        if tmp_mp3 and os.path.exists(tmp_mp3):
            try:
                os.remove(tmp_mp3)
            except OSError:
                pass


def wait_for_wake_word(threshold: float = 0.25):
    oww_model.reset()
    print("\nWaiting for 'Hey Jarvis'...")
    with sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=1280) as stream:
        while True:
            audio_chunk, _ = stream.read(1280)
            boosted_chunk = boost_audio(audio_chunk.flatten())
            if oww_model.predict(boosted_chunk).get("hey_jarvis", 0) > threshold:
                print("Wake word detected!")
                return


def assistant_loop():
    global session_active
    while True:
        wait_for_wake_word()
        session_active = True
        idle_misses = 0
        show_popup("Listening...", status_tag="JARVIS")

        while session_active:
            audio = record_until_pause()
            if audio is None:
                idle_misses += 1
                if idle_misses >= 2:
                    print("Auto-sleeping due to inactivity.")
                    session_active = False
                    hide_popup()
                continue

            idle_misses = 0
            show_popup("Thinking...", status_tag="THINKING")
            wav_bytes = audio_to_wav_bytes(audio, sample_rate=8000)

            try:
                response = chat.send_message(
                    [
                        types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                        "Execute any requested tools completely first, then respond warmly and naturally in English (1-3 sentences).",
                    ]
                )
                if response.text:
                    speak(response.text)
                if session_active:
                    show_popup("Listening...", status_tag="LISTENING")
            except Exception as e:
                print(f"Error: {e}")
                show_popup("Hit a snag — try again.", status_tag="ERROR")
                time.sleep(0.8)


threading.Thread(target=assistant_loop, daemon=True).start()
root.mainloop()