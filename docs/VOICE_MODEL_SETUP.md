# Offline voice model setup

MANISHA offers two small Vosk models through Settings:

| Language | Model | Approx. download |
|---|---|---:|
| Hindi | `vosk-model-small-hi-0.22` | 42 MB |
| English (US) | `vosk-model-small-en-us-0.15` | 40 MB |

Both models are listed by the official Vosk project as Apache 2.0. The Vosk model guide describes small models as suitable for desktop/mobile use and approximately 300 MB runtime memory; actual use varies by model and workload.

## Setup

1. Open MANISHA → Settings.
2. Choose Hindi or English.
3. Select **Download offline model** and wait for the completion message.
4. Explicitly enable the microphone and select **Apply & Start listening**.
5. Use **Stop listening** to turn the microphone off.

The model is stored in the user's MANISHA application-data folder. It is downloaded only when the user clicks the button. Wake detection is local; audio chunks are transient and are not recorded to disk or sent to a cloud provider by the wake-word module.

## Safety and limitations

- Downloads use fixed HTTPS URLs from the official Vosk model host; arbitrary URLs are not accepted.
- The installer enforces download and expanded-size limits, rejects path traversal and symbolic links, and validates required model files before moving a model into its final location.
- The official model page does not publish a checksum for these files, so the installer does not claim cryptographic checksum verification.
- Hindi wake phrase matching includes common Devanagari spellings of “MANISHA”; recognition still depends on Vosk transcription quality.
- This is speech-recognition-based wake detection, not a dedicated neural wake-word detector. Background recognition can use CPU and memory.
- Microphone access defaults OFF. Previously enabled listening starts on app launch until the user stops or disables it.
- Cloud AI responses still require a separately configured AI provider.

## Official model reference

https://alphacephei.com/vosk/models

## Offline voice replies

The Settings page includes **Speak MANISHA replies using offline Windows voice**. It is OFF by default. When enabled, MANISHA uses the voices already installed in Windows through the optional pyttsx3/SAPI backend. Speech is generated locally; no text is sent to a cloud TTS service. Use **Stop speaking** or issue a new voice command to interrupt the current utterance.

Hindi speech quality depends on whether a Hindi voice is installed in Windows. If Windows has no suitable Hindi voice, install a Hindi speech voice through Windows language/speech settings; MANISHA does not silently download a voice pack. English output uses an installed English system voice. TTS does not require a cloud provider, but AI-generated replies still do.


## Hands-free conversation window

After the wake phrase is detected, MANISHA keeps the voice session active for up to 30 seconds. Each recognized follow-up utterance refreshes that window, so the user can continue speaking without repeating “MANISHA” before every command. If no follow-up is recognized before the window expires, the session returns to wake-word-only mode. The microphone remains enabled only when the user has explicitly enabled wake-word listening in Settings; audio remains local and transient.


## Offline speech speed

The Settings page includes a local speaking-speed slider (120–220 words-per-minute engine rate, default 175). The selected value is stored with local preferences and applied to the installed Windows speech engine. This adjusts pace only; available voices and Hindi pronunciation remain dependent on Windows-installed voices.


## Choosing an offline Windows voice

Open Settings and use **Windows speaking voice** to select one of the voices installed in Windows, or choose **System default**. MANISHA reads the available voice names and language hints from the local Windows speech engine. The selected voice ID and speaking rate are saved locally and applied to future replies. No cloud text-to-speech service is used. Hindi voices appear only when a compatible Hindi voice is installed in Windows; MANISHA does not download voice packs automatically.


## Voice discovery and recovery

Opening Settings checks installed Windows speaking voices in a background worker so the desktop interface remains responsive. Use **Refresh voices** after installing a Windows speech voice to update the list. If a previously selected voice is no longer installed, MANISHA falls back to the Windows System default instead of disabling speech; refresh the list and save the replacement selection when convenient.
