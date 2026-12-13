#include <cstdint>
#include <new>

/*
 * TOOLCHAIN SMOKE TEST ONLY.
 * This is deliberately not the Acoustic Studio DSP. It verifies that the
 * Emscripten CI toolchain can compile and export the intended C ABI.
 */
struct SmokeProcessor {
  float gain;
  uint32_t channels;
};

extern "C" {

#if defined(__EMSCRIPTEN__)
#define WASM_EXPORT(name) __attribute__((used, visibility("default"), export_name(name)))
#else
#define WASM_EXPORT(name)
#endif

WASM_EXPORT("acoustic_create")
uint32_t acoustic_create(double sample_rate, uint32_t channels) {
  if (sample_rate < 8000.0 || sample_rate > 384000.0 ||
      (channels != 1 && channels != 2)) return 0;
  auto* p = new (std::nothrow) SmokeProcessor{1.0f, channels};
  return static_cast<uint32_t>(reinterpret_cast<uintptr_t>(p));
}

WASM_EXPORT("acoustic_process")
int32_t acoustic_process(uint32_t handle, const float* input,
                         float* output, uint32_t frames) {
  auto* p = reinterpret_cast<SmokeProcessor*>(static_cast<uintptr_t>(handle));
  if (!p || !input || !output || frames > 4096) return 1;
  const uint32_t count = frames * p->channels;
  for (uint32_t i = 0; i < count; ++i) output[i] = input[i] * p->gain;
  return 0;
}

WASM_EXPORT("acoustic_destroy")
void acoustic_destroy(uint32_t handle) {
  auto* p = reinterpret_cast<SmokeProcessor*>(static_cast<uintptr_t>(handle));
  delete p;
}

}
