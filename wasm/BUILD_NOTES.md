# Emscripten build notes

This file records the exact build boundary; it is not a claim that the DSP is already built for WebAssembly.

## Toolchain

- Windows 10/11
- Emscripten SDK (emsdk), activated in the current terminal
- CMake with the Emscripten toolchain file
- C++17

## Expected outputs

The eventual browser build should emit:
- `acoustic_dsp.js` — Emscripten loader/glue
- `acoustic_dsp.wasm` — compiled DSP and C ABI adapter

## Required linker properties

The final build must export the three C ABI functions in `acoustic_wasm_api.h`, provide memory allocation to the host bridge, and avoid pthreads/shared memory unless the Safari deployment is deliberately configured for cross-origin isolation. The AudioWorklet must not call into the module until initialization and processor preparation have completed.

## Why there is no build command yet

The original DSP source and its CMake target are not in this repository. Guessing source filenames, include paths, class constructors, or the `AudioProcessor` configuration would produce a misleading build. Once the real source tree is available, add the adapter and use its actual target/source list in the Emscripten build.
