# MANISHA ULTIMATE — fresh source build

A lightweight Windows desktop assistant foundation for Windows 11 and modest hardware (8 GB RAM, integrated graphics).

## Implemented scope (see docs/STATUS.md for verification)
- Bounded PDF and Word document text extraction; create new DOCX reports without overwriting existing files.
- Tkinter desktop interface and local SQLite task manager.
- Excel utilities and read-only AI tools.
- Secure local memory storage service.
- Offline wake-word detection integrated into desktop Settings, with microphone opt-in and visible status.
- One-click download and validation of small official Hindi/English Vosk models; models are stored under the user's MANISHA app-data folder.
- Optional offline Windows speech replies using installed system voices, with stop/interrupt support; speech output is OFF by default.

## Wake word (development preview)
MANISHA is intended to wake on the standalone word **“MANISHA”** (case-insensitive), without requiring a push-to-talk button. The wake-word engine processes microphone audio locally and does not save audio recordings or send them to an AI provider.

Wake-word operation requires the optional `voice` dependencies and a compatible Vosk model installed locally. The Settings page can download the small Hindi or English model directly from the official Vosk model host. Model downloads are checked for size, archive path traversal, symbolic links, expansion limits, and required model files before installation. Hindi wake-word transcript variants are recognized. This is still a speech-recognition-based wake phrase rather than a dedicated neural wake-word detector; recognition quality depends on the selected language model and microphone.

The Windows installer includes the optional Vosk and sounddevice dependencies. Select a language in Settings and download its model once. The listener callback runs on a background thread; GUI code must marshal updates to its UI thread.

## Privacy and controls
- Microphone listening must be opt-in, visibly indicated, and easy to pause/stop.
- Audio is processed in memory; no audio files are created.
- Wake detection is local. Cloud AI is only used after the user intentionally gives a command and the configured provider is available.

## Windows installer
The Windows CI workflow builds a GUI executable and Inno Setup installer. Inspect the latest successful workflow and artifact before distributing an installer.


## Read-only operations simulations

AI Chat exposes four deterministic scenario tools:
- `inventory.simulate_replenishment`: stock cover, reorder point and suggested replenishment quantity.
- `operations.simulate_workload_capacity`: estimated capacity, order shortfall and additional hours.
- `logistics.simulate_delivery_delay`: projected delivery date and late-day estimate.
- `operations.simulate_process_improvement`: baseline/proposed processing time and time saved.

All calculations use explicit user-supplied assumptions. They do not read or modify production inventory, staff schedules, shipments, carrier status or warehouse systems. They are planning estimates, not forecasts calibrated against live operational data.

## Additional verified implementation scope

- A deterministic Decimal calculator is available to AI chat through the normal permission-gated tool registry. Its AST evaluator allows bounded arithmetic and selected math functions only; it never executes Python source.
- Specialist task/context and returned analysis text pass through conservative secret-pattern redaction before provider transmission or return to the main agent.
- The optional C++ native library computes bounded RGB luminance statistics from a downscaled sample of an explicitly consented screenshot. Native failure preserves the original Python/Pillow preview path.
- Packaged Windows builds include Tesseract with English and Hindi language data; actual OCR quality must still be smoke-tested on a clean Windows device.

These features remain subject to the exact-head Windows CI and clean-device release gates. Optional third-party services require separately configured supported integrations and credentials. Uniware and GeM integrations are outside the current project scope.

## MANISHA VISION AI (live camera preview)

The Vision AI workspace supports explicit-consent live camera analysis with an in-memory preview, scene Q&A, local OCR (English/Hindi/bilingual when Tesseract language data is installed), and optional local object detection/tracking from a user-supplied YOLOv8 ONNX model plus labels. Bounding boxes, class labels, confidence and session-scoped track IDs can be overlaid on the preview. Camera capture is never automatic; Stop, leaving the Vision AI page, or closing MANISHA ends the session. Frames are not recorded or saved by MANISHA. Local OCR runs on the device and is not sent to the configured vision provider.

Install the optional free camera dependency with `pip install ".[vision]"`. Local detection requires a compatible model and labels file supplied by the user; MANISHA does not download model weights. The supported detector is not a universal open-world classifier. Cloud scene understanding requires a configured vision-capable provider/model, and provider-side frame handling follows that provider's privacy and retention terms. Web, Photos, Videos and News research actions open external search pages; results are not embedded or independently verified inside the popup. MANISHA does not identify people or infer sensitive personal traits. CI, real-camera, OCR-engine and clean-device smoke testing remain pending.
