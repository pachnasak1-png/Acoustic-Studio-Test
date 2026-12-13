# Acoustic Studio — WebAssembly integration scaffold

This directory prepares the browser audio path for the agreed Windows → C++17 → Emscripten/WebAssembly → AudioWorklet → iPad Safari architecture.

## Current status

This is an integration scaffold, not a completed DSP port. The existing browser diagnostic at the repository root is intentionally unchanged. The DSP source tree is not present in this repository, so the bridge implementation cannot yet call the real `acoustic::AudioProcessor` API.

## Planned build

Use the Emscripten SDK on Windows (PowerShell or the Emscripten Command Prompt). Once the original DSP source tree is available, add a small C ABI adapter implementing the functions declared in `acoustic_wasm_api.h`, then build a standalone WebAssembly module.

The C ABI is deliberately separate from the C++ DSP classes. This keeps C++ names, exceptions, and object layout out of JavaScript and gives the AudioWorklet a stable interface.

## Required adapter contract

Implement these exported functions:

- `acoustic_create(sample_rate, channels)`: prepare one processor instance; return an opaque handle or zero on failure.
- `acoustic_process(handle, input, output, frames)`: process interleaved float32 PCM in-place-safe buffers; return zero on success.
- `acoustic_destroy(handle)`: release the instance.

The adapter must allocate and prepare the DSP processor before audio callbacks begin. `acoustic_process` must not allocate, lock, log, or perform file/UI work. Handle lifetime and buffer bounds must be validated.

## Next integration step

Place the original DSP source tree in the project (or provide its repository URL). Then implement the adapter against the actual headers and compile it with Emscripten. Do not substitute a fake DSP implementation or claim hardware latency/audio validation from a successful compile.
