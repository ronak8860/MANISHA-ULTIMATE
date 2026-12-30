# MANISHA multi-language runtime architecture

## Current rollout stage

The application remains Python-first while native components are introduced behind a versioned C ABI. This is an incremental migration, not a rewrite. Existing Python behavior and the existing permission controller remain the source of truth.

## Component responsibilities

| Component | Language | Initial responsibility | Current boundary |
|---|---|---|---|
| AI orchestration, memory, specialist agents, workflows | Python | Product logic and provider integration | Existing application |
| Native performance library | C++17 | Bounded image-buffer validation; future measured hot paths | Stable C ABI, ABI version 1 |
| Policy observation library | Rust | Conservative deny-only supplemental classifier for protected action names | C ABI, ABI version 1; Python remains final authority |
| Control-center UI | Python/Tkinter today | Existing Windows desktop interface | UI migration is not part of this batch |
| Data persistence | SQLite / SQL | Local structured state | Existing Python data layer |

Java, TypeScript, Go and additional native services are intentionally not introduced until a concrete workload justifies their runtime, packaging and maintenance cost. More languages alone do not create more intelligence.

## Native module contract

- Native libraries are optional at startup; missing or incompatible DLLs must not prevent Python application startup.
- Only fixed, packaged DLL names from the application's native directory are eligible for loading. Task text, model output and user-provided paths are never passed to the loader.
- Both native libraries expose an integer ABI version. The Python loader reports ready, partially available, ABI mismatch or not packaged.
- C++ exports primitive C-compatible types only. No STL objects, C++ exceptions, allocator ownership or compiler-specific classes cross the ABI.
- The native image-analysis entry point computes bounded RGB/RGBA luminance statistics from a caller-owned in-memory buffer; it never captures, stores or retains a screenshot.
- Rust exports a small C ABI and treats null or invalid action strings as protected.
- The Rust classifier is a conservative deny-only supplemental guard. It cannot grant permissions or override Python decisions; existing Python ToolRegistry and permission checks remain the final authority.

## Build and verification

Windows CI compiles the C++ DLL with CMake/MSVC, runs its CTest contract, runs Rust unit tests, builds the Rust DLL, runs Python tests and packages both DLLs into the one-file PyInstaller executable. The C++ test executable receives a copy of its DLL beside it for deterministic Windows loading.

The native C++ image path validates buffer dimensions and computes luminance statistics for a consented screenshot copy. It does not independently capture the screen, drive mouse/keyboard input or accelerate OCR. Tesseract is bundled with English and Hindi language data for packaged Windows builds; real-device OCR accuracy and runtime still require smoke testing.

## Migration gates

1. Keep Python fallback behavior operational.
2. Define and test the C ABI before native feature work.
3. Add one measured native capability at a time.
4. Keep security enforcement fail-closed and centrally reviewed; do not treat a mirrored policy classifier as a security boundary.
5. Bundle native binaries from the same CI build that tests them.
6. Run clean Windows 11 installation and runtime smoke tests before release.
