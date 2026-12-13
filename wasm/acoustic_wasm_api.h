#pragma once

/*
 * Stable C ABI between the C++ DSP adapter and the browser AudioWorklet.
 *
 * Buffer format:
 *   - float32 samples
 *   - interleaved channels
 *   - input and output each contain frames * channels samples
 *
 * The adapter owns the underlying C++ processor object. The browser must
 * create it before processing and destroy it only after processing stops.
 */

#include <stdint.h>

#if defined(__EMSCRIPTEN__)
  #define ACOUSTIC_WASM_EXPORT __attribute__((used))
#else
  #define ACOUSTIC_WASM_EXPORT
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef uint32_t acoustic_handle;

/* Returns a non-zero handle on success, zero on failure. */
ACOUSTIC_WASM_EXPORT
acoustic_handle acoustic_create(double sample_rate, uint32_t channels);

/* Returns 0 on success; non-zero on invalid handle/arguments or DSP failure. */
ACOUSTIC_WASM_EXPORT
int32_t acoustic_process(
    acoustic_handle handle,
    const float* input_interleaved,
    float* output_interleaved,
    uint32_t frames);

/* Destroys a handle created by acoustic_create. */
ACOUSTIC_WASM_EXPORT
void acoustic_destroy(acoustic_handle handle);

#ifdef __cplusplus
}
#endif
