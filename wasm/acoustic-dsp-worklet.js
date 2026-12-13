/*
 * AudioWorklet host for the Acoustic Studio WASM ABI.
 *
 * Expects a standalone WebAssembly module exporting:
 *   memory, malloc(size), free(ptr),
 *   acoustic_create(sampleRate, channels),
 *   acoustic_process(handle, inputPtr, outputPtr, frames),
 *   acoustic_destroy(handle)
 *
 * The DSP instance and scratch buffers are prepared before process() runs.
 * process() performs no allocations, logging, or asynchronous work.
 */
class AcousticDspProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.instance = null;
    this.heapF32 = null;
    this.handle = 0;
    this.inputPtr = 0;
    this.outputPtr = 0;
    this.channels = 0;
    this.maxFrames = 128;
    this.ready = false;
    this.initializing = false;
    this.reportedProcessError = false;
    this.port.onmessage = (event) => {
      if (event.data?.type === "init") this.initialize(event.data);
      if (event.data?.type === "dispose") this.release();
    };
  }

  async initialize({ wasmUrl, channels = 1 }) {
    if (this.ready || this.initializing) return;
    this.initializing = true;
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

      const bytesNeeded = this.maxFrames * channels * Float32Array.BYTES_PER_ELEMENT;
      this.inputPtr = exports.malloc(bytesNeeded);
      this.outputPtr = exports.malloc(bytesNeeded);
      if (!this.inputPtr || !this.outputPtr) throw new Error("WASM scratch allocation failed");

      this.refreshHeapView();
      this.ready = true;
      this.port.postMessage({ type: "ready", sampleRate, channels });
    } catch (error) {
      this.release();
      this.port.postMessage({ type: "error", message: error?.message || String(error) });
    } finally {
      this.initializing = false;
    }
  }

  refreshHeapView() {
    const buffer = this.instance.memory.buffer;
    if (!this.heapF32 || this.heapF32.buffer !== buffer) {
      this.heapF32 = new Float32Array(buffer);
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
    this.heapF32 = null;
    this.instance = null;
  }

  process(inputs, outputs) {
    const input = inputs[0];
    const output = outputs[0];
    if (!output || output.length === 0) return true;

    // Fail closed: no dry microphone passthrough before DSP is ready.
    if (!this.ready || !input || input.length < this.channels) {
      for (const channel of output) channel.fill(0);
      return true;
    }

    const frames = output[0].length;
    const channels = this.channels;
    if (frames > this.maxFrames || output.length < channels) {
      for (const channel of output) channel.fill(0);
      return true;
    }

    this.refreshHeapView();
    const heap = this.heapF32;
    const inputOffset = this.inputPtr >>> 2;
    const outputOffset = this.outputPtr >>> 2;

    for (let frame = 0; frame < frames; frame++) {
      for (let channel = 0; channel < channels; channel++) {
        heap[inputOffset + frame * channels + channel] = input[channel][frame] || 0;
      }
    }

    const status = this.instance.acoustic_process(
      this.handle, this.inputPtr, this.outputPtr, frames
    );
    if (status !== 0) {
      for (const channel of output) channel.fill(0);
      if (!this.reportedProcessError) {
        this.reportedProcessError = true;
        this.port.postMessage({ type: "process-error", status });
      }
      return true;
    }

    for (let frame = 0; frame < frames; frame++) {
      for (let channel = 0; channel < output.length; channel++) {
        output[channel][frame] = channel < channels
          ? heap[outputOffset + frame * channels + channel]
          : 0;
      }
    }
    return true;
  }
}

registerProcessor("acoustic-dsp-processor", AcousticDspProcessor);
