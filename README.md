# MANISHA ULTIMATE — fresh source build

A lightweight Windows desktop assistant foundation for Windows 11 and modest hardware (8 GB RAM, integrated graphics).

## Current verified scope
- Tkinter desktop interface and local SQLite task manager.
- Excel utilities and read-only AI tools.
- Secure local memory storage service.
- Offline wake-word detection service (Vosk + microphone backend); this is an engine foundation and is not yet wired into the desktop UI or command capture.

## Wake word (development preview)
MANISHA is intended to wake on the standalone word **“MANISHA”** (case-insensitive), without requiring a push-to-talk button. The wake-word engine processes microphone audio locally and does not save audio recordings or send them to an AI provider.

Wake-word operation requires the optional `voice` dependencies and a compatible Vosk model installed locally. The desktop UI integration, model setup/download flow, microphone permission controls, and full spoken-command capture are not yet implemented. Do not treat the wake-word service alone as a complete hands-free assistant.

Install development voice dependencies with `pip install -e ".[voice,test]"`. Supply a local Vosk model directory to `VoskWakeWordListener`. The listener callback runs on a background thread; GUI code must marshal updates to its UI thread.

## Privacy and controls
- Microphone listening must be opt-in, visibly indicated, and easy to pause/stop.
- Audio is processed in memory; no audio files are created.
- Wake detection is local. Cloud AI is only used after the user intentionally gives a command and the configured provider is available.

## Windows installer
The Windows CI workflow builds a GUI executable and Inno Setup installer. Inspect the latest successful workflow and artifact before distributing an installer.
