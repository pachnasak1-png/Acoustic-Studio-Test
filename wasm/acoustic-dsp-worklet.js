/*
 * AudioWorklet host for the Acoustic Studio WASM ABI.
 *
 * Expects a standalone WebAssembly module exporting:
 *   memory, malloc(size), free(ptr),
 *   acoustic_create(sampleRate, channels),
 *   acoustic_process(handle, inputPtr, outputPtr, frames),
 *   acoustic_destroy(handle)
 *
 * The final Emscripten link settings must be chosen to match this contract.
 * DSP instance and scratch buffers are created in processor initialization,
 * never in the real-time process() callback.
 */
class AcousticDspProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.instance = null;
    this.handle = 0;
    this.inputPtr = 0;
    this.outputPtr = 0;
    this.channels = 0;
    this.maxFrames = 128;
    this.ready = false;
    this.port.onmessage = (event) => {
      if (event.data?.type === "init") this.initialize(event.data);
    };
  }

  async initialize({ wasmUrl, channels = 1 }) {
    try {
      if (!wasmUrl) throw new Error("Missing wasmUrl");
      if (channels !== 1 && channels !== 2) {
        throw new Error("Only mono or stereo is supported");
      }

      const response = await fetch(wasmUrl);
      if (!response.ok) throw new Error(`WASM fetch failed: ${response.status}`);
      const bytes = await response.arrayBuffer();
      const result = await WebAssembly.instantiate(bytes, {});
      const exports = result.instance.exports;

      for (const name of [
        "memory", "malloc", "free",
        "acoustic_create", "acoustic_process", "acoustic_destroy"
      ]) {
        if (!(name in exports)) throw new Error(`WASM export missing: ${name}`);
      }

      this.instance = exports;
      this.channels = channels;
      this.handle = exports.acoustic_create(sampleRate, channels);
      if (!this.handle) throw new Error("DSP processor preparation failed");

      const sampleCapacity = this.maxFrames * channels;
      this.inputPtr = exports.malloc(sampleCapacity * Float32Array.BYTES_PER_ELEMENT);
      this.outputPtr = exports.malloc(sampleCapacity * Float32Array.BYTES_PER_ELEMENT);
      if (!this.inputPtr || !this.outputPtr) throw new Error("WASM scratch allocation failed");

      this.ready = true;
      this.port.postMessage({ type: "ready", sampleRate, channels });
    } catch (error) {
      this.release();
      this.port.postMessage({ type: "error", message: error?.message || String(error) });
    }
  }

  release() {
    this.ready = false;
    const e = this.instance;
    if (e) {
      if (this.handle) e.acoustic_destroy(this.handle);
      if (this.inputPtr) e.free(this.inputPtr);
      if (this.outputPtr) e.free(this.outputPtr);
    }
    this.handle = this.inputPtr = this.outputPtr = 0;
    this.instance = null;
  }

  process(inputs, outputs) {
    const input = inputs[0];
    const output = outputs[0];
    if (!output?.length) return true;

    // Until the DSP module is ready, pass silence rather than unprocessed
    // microphone audio to the output.
    if (!this.ready || !input?.length) {
      for (const channel of output) channel.fill(0);
      return true;
    }

    const frames = output[0].length;
    const channels = this.channels;
    if (frames > this.maxFrames || input.length < channels || output.length < channels) {
      for (const channel of output) channel.fill(0);
      return true;
    }

    const e = this.instance;
    // Refresh the view each quantum in case WebAssembly memory has grown.
    const heap = new Float32Array(e.memory.buffer);
    const inputOffset = this.inputPtr >>> 2;
    const outputOffset = this.outputPtr >>> 2;

    for (let frame = 0; frame < frames; frame++) {
      for (let channel = 0; channel < channels; channel++) {
        heap[inputOffset + frame * channels + channel] = input[channel][frame] || 0;
      }
    }

    const status = e.acoustic_process(this.handle, this.inputPtr, this.outputPtr, frames);
    if (status !== 0) {
      for (const channel of output) channel.fill(0);
      this.port.postMessage({ type: "process-error", status });
      return true;
    }

    const processed = new Float32Array(e.memory.buffer);
    for (let frame = 0; frame < frames; frame++) {
      for (let channel = 0; channel < output.length; channel++) {
        output[channel][frame] = channel < channels
          ? processed[outputOffset + frame * channels + channel]
          : 0;
      }
    }
    return true;
  }
}

registerProcessor("acoustic-dsp-processor", AcousticDspProcessor);
