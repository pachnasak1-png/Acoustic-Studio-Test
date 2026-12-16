# StageMix AI Studio — PC V2

Windows local application that prepares StageMixAI v1 Song Packs for StageMix AI Live V2.34.

## Features
- Real 4-stem separation with Demucs HTDemucs: Vocals, Drums, Bass, Other.
- NVIDIA CUDA PyTorch installation is attempted when the NVIDIA driver tool is present; CPU PyTorch is the fallback.
- Local browser preview of all four WAV stems.
- Song metadata, base/target BPM, meter, count-in defaults, click/count volumes and per-stem gains.
- Exports an uncompressed ZIP-based `.stagemix` file with the StageMixAI v1 manifest and the exact stem paths expected by Live V2.34.
- Export rejects stem duration drift over 0.10 seconds and mismatched sample rates.

## Windows setup
1. Install Python 3.11 64-bit from python.org. Enable the Python Launcher and PATH options.
2. Extract this folder to a writable folder, for example Desktop\StageMixStudio.
3. Double-click START_WINDOWS.bat. First setup downloads PyTorch, Demucs, supporting packages and (on first separation) the HTDemucs model. Several GB of disk space and internet access may be required.
4. Keep the terminal window open.
5. Open http://127.0.0.1:8765 in Chrome or Edge.
6. Click ตรวจระบบ. Confirm PyTorch is ready and inspect whether it reports the RTX GPU or CPU mode.
7. Choose one original song and click แยกเสียง 4 Stem ด้วย AI.
8. Wait for the job to complete; preview Vocals, Drums, Bass and Other. Listen for leakage/artifacts.
9. Set song title, BPM, meter and levels. Export the .stagemix pack.
10. Transfer the pack to iPad and import it into StageMix AI Live V2.34.

## NVIDIA notes
- The launcher checks for `nvidia-smi` and attempts PyTorch 2.5.1 + CUDA 12.1 wheels for Windows/Python 3.11.
- If that installation fails, it falls back to CPU PyTorch. If CUDA is not available in the health panel, the application must not claim GPU acceleration.
- GPU availability depends on a working NVIDIA driver and compatible system. The user's RTX 4060 has not yet been tested by this assistant.

## Audio / compatibility notes
- Demucs HTDemucs produces four source-separated stems; separation quality depends on the mix and is not perfect.
- WAV files are kept as WAV data inside ZIP entries named `stems/{stem}.audio`, matching the Live V2.34 decoder's manifest path convention.
- The iPad generates Click and Count-in; they are not additional stem audio files.
- BPM change in Live V2.34 is varispeed (pitch changes); it is not time-stretch.
- PC Studio is bound to 127.0.0.1 only. It is not exposed as a public or LAN service.
- The application has passed automated format/syntax checks only. Actual Windows installation, RTX 4060 acceleration, full-length AI separation and iPad audio playback still require end-to-end verification.

## Troubleshooting
- If CUDA is unavailable, verify the NVIDIA driver and re-run START_WINDOWS.bat; CPU mode remains available but can be much slower.
- If the first model download fails, reconnect to the internet and retry.
- If an audio decoder fails, convert the source to WAV and retry.
- Do not close the terminal while a separation or export job is running.
