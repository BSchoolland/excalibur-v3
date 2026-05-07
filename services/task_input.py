from enum import Enum
import os
import subprocess
import vosk
import sounddevice as sd
from ai_overlay import AIOverlay
from pynput import keyboard
import asyncio
import json
import queue
import threading
import time

class TaskInputMode(Enum):
    VOICE = "voice"
    BUTTON = "button"
    TEXT = "text"

def check_audio_config():
    """Check and optimize audio configuration for device sharing"""
    try:
        # Check if PulseAudio is running
        result = subprocess.run(['pulseaudio', '--check'], 
                              capture_output=True, text=True, check=False)
        if result.returncode != 0:
            print("PulseAudio not running, trying to start...")
            subprocess.run(['pulseaudio', '--start'], check=False)
        
        # List available audio devices
        try:
            devices = sd.query_devices()
            print(f"Available audio devices: {len(devices)} total")
            default_input = sd.query_devices(kind='input')
            print(f"Default input device: {default_input['name']} (ID: {default_input.get('index', 'N/A')})")
        except Exception as e:
            print(f"Could not query audio devices: {e}")
            return False
            
    except Exception as e:
        print(f"Audio configuration check failed: {e}")
        return False
    return True

class TaskInput:
    def __init__(self, overlay: AIOverlay):
        self.mode = TaskInputMode.BUTTON
        self.isListeningForTask = False
        self.overlay = overlay
        self.listener = None
        self.f13_future = None
        self.event_loop = None
        self.mode_changed = None  # Will be initialized when needed
        
        # Check if audio is working
        self.isAudioWorking = check_audio_config()
        
        if self.isAudioWorking:
            # Initialize Vosk model
            print("Loading Vosk model...")
            if not os.path.exists("vosk-model-small"):
                print("Downloading small Vosk model...")
                subprocess.run(["wget", "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"], check=True)
                subprocess.run(["unzip", "vosk-model-small-en-us-0.15.zip"], check=True)
                subprocess.run(["mv", "vosk-model-small-en-us-0.15", "vosk-model-small"], check=True)
                subprocess.run(["rm", "vosk-model-small-en-us-0.15.zip"], check=True)

            self.model = vosk.Model("vosk-model-small")
            print("Small Vosk model loaded successfully")
            print("Push-to-talk mode (F13 to activate, Alt+F13 to switch modes)")
        else:
            print("WARNING: Audio is not working, text mode only")
            self.mode = TaskInputMode.TEXT
            self.model = None
            print("Text mode only (F13 to activate)")

    def set_mode(self, mode):
        self.mode = mode
        if self.mode == TaskInputMode.BUTTON:
            mode_name = "push-to-talk"
        elif self.mode == TaskInputMode.TEXT:
            mode_name = "text input"
        else:
            mode_name = "voice activation"
        
        # Show message briefly then hide it
        self.overlay.showMessage(f"Switched to {mode_name} mode", "Excalibur")
        threading.Timer(2, self.overlay.hide).start()

    def get_mode(self):
        return self.mode

    def record_and_transcribe(self):
        """Record audio and transcribe using Vosk"""
        self.overlay.showMessage("Listening for task...", "Excalibur")
        
        q = queue.Queue()
        samplerate = 16000

        def callback(indata, frames, time, status):
            q.put(bytes(indata))

        rec = vosk.KaldiRecognizer(self.model, samplerate)
        print("Recording... Speak now.")
        
        with sd.RawInputStream(samplerate=samplerate, blocksize=8000, dtype='int16',
                               channels=1, callback=callback):
            silence_count = 0
            while True:
                data = q.get()
                if rec.AcceptWaveform(data):
                    result = rec.Result()
                    break
                # Check for silence (no speech detected for a while)
                res = json.loads(rec.PartialResult())
                if not res.get("partial"):
                    silence_count += 1
                else:
                    silence_count = 0
                if silence_count > 20:  # ~2 seconds of silence
                    result = rec.FinalResult()
                    break
        
        print("Transcription result:")
        print(result)
        
        result_json = json.loads(result)
        return result_json["text"]

    async def wait_for_task(self):
        self.event_loop = asyncio.get_event_loop()
        key_pressed = asyncio.Event()
        self.mode_changed = asyncio.Event()
        
        # Track modifier keys
        alt_pressed = False
        
        def on_press(key):
            nonlocal alt_pressed
            
            # Track Alt key state
            if key == keyboard.Key.alt_l or key == keyboard.Key.alt_r:
                alt_pressed = True
                return
                
            if key == keyboard.Key.f13:
                print(f"F13 detected! Alt pressed: {alt_pressed}")  # Debug output
                if alt_pressed:
                    # Alt+F13 detected - toggle mode
                    print("Mode toggle requested")  # Debug output
                    if self.isAudioWorking:
                        if self.mode == TaskInputMode.BUTTON:
                            self.set_mode(TaskInputMode.TEXT)
                        else:
                            self.set_mode(TaskInputMode.BUTTON)
                    else:
                        self.overlay.showMessage("Audio not available - staying in text mode", "Excalibur")
                    alt_pressed = False  # Reset alt state
                    return
                
                # Regular F13 press - activate task input immediately
                print("Task activation requested")  # Debug output
                self.event_loop.call_soon_threadsafe(key_pressed.set)

        def on_release(key):
            nonlocal alt_pressed
            
            # Track Alt key release
            if key == keyboard.Key.alt_l or key == keyboard.Key.alt_r:
                alt_pressed = False

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.listener.start()
        
        try:
            while True:
                # Wait for key press
                await key_pressed.wait()
                key_pressed.clear()
                
                if self.mode == TaskInputMode.BUTTON and self.isAudioWorking:
                    # Audio mode - record and transcribe
                    task = await asyncio.get_event_loop().run_in_executor(None, self.record_and_transcribe)
                    if task and task.strip() and task.strip().lower() != "huh":
                        return task
                    else:
                        self.overlay.showMessage("No task detected", "Excalibur")
                        time.sleep(2)
                        continue
                else:
                    # Text mode
                    return self.overlay.request_text_input("Enter task")
                    
        finally:
            if self.listener:
                self.listener.stop()
    
    def wait_for_text(self):
        return self.overlay.request_text_input("Enter task")
    
