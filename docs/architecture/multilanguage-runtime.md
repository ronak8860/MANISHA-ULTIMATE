# MANISHA multi-language runtime architecture

## Current rollout stage

The application remains Python-first while native components are introduced behind a versioned C ABI. This is an incremental migration, not a rewrite. Existing Python behavior and the existing permission controller remain the source of truth.

## Component responsibilities

| Component | Language | Initial responsibility | Current boundary |
|---|---|---|---|
| AI orchestration, memory, specialist agents, workflows | Python | Product logic and provider integration | Existing application |
| Native performance library | C++17 | Bounded image-buffer validation; future measured hot paths | Stable C ABI, ABI version 1 |
| Policy observation library | Rust | Fail-closed classification of protected action names for diagnostics | C ABI, ABI version 1; not enforcement authority |
| Control-center UI | Python/Tkinter today | Existing Windows desktop interface | UI migration is not part of this batch |
| Data persistence | SQLite / SQL | Local structured state | Existing Python data layer |

Java, TypeScript, Go and additional native services are intentionally not introduced until a concrete workload justifies their runtime, packaging and maintenance cost. More languages alone do not create more intelligence.

## Native module contract

- Native libraries are optional at startup; missing or incompatible DLLs must not prevent Python application startup.
- Only fixed, packaged DLL names from the application's native directory are eligible for loading. Task text, model output and user-provided paths are never passed to the loader.
- Both native libraries expose an integer ABI version. The Python loader reports ready, partially available, ABI mismatch or not packaged.
- C++ exports primitive C-compatible types only. No STL objects, C++ exceptions, allocator ownership or compiler-specific classes cross the ABI.
- Rust exports a small C ABI and treats null or invalid action strings as protected.
- The Rust classifier is diagnostic only. Existing Python ToolRegistry and permission checks remain authoritative until a separately reviewed security migration is designed and verified.

## Build and verification

Windows CI compiles the C++ DLL with CMake/MSVC, runs its CTest contract, runs Rust unit tests, builds the Rust DLL, runs Python tests and packages both DLLs into the one-file PyInstaller executable. The C++ test executable receives a copy of its DLL beside it for deterministic Windows loading.

The current native C++ function validates image-buffer dimensions and byte counts; it does not yet capture the screen, drive mouse/keyboard input or accelerate OCR. Those capabilities require separate implementations and performance benchmarks before being marked complete.

## Migration gates

1. Keep Python fallback behavior operational.
2. Define and test the C ABI before native feature work.
3. Add one measured native capability at a time.
4. Keep security enforcement fail-closed and centrally reviewed; do not treat a mirrored policy classifier as a security boundary.
5. Bundle native binaries from the same CI build that tests them.
6. Run clean Windows 11 installation and runtime smoke tests before release.
