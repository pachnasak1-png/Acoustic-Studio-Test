# StageMix AI Studio — PC V3

Windows-local PC application for real 4-stem AI separation and Song Pack export for StageMix AI Live V2.34.

## What it does
- Runs Demucs HTDemucs to separate an original song or the audio track from a video into Vocals, Drums, Bass and Other. Supports WAV, MP3, FLAC, M4A, OGG, AIFF, MP4, MOV, MKV and WEBM source files; video is processed with FFmpeg using `-vn` so only audio is extracted.
- Requires NVIDIA driver tooling and runs with NVIDIA CUDA. The Windows launcher stops if the CUDA runtime or GPU is unavailable; it does not silently fall back to CPU.
- Provides a DAW-style PC workstation with synchronized four-stem transport (Play/Pause/Stop/seek), individual stem preview, per-stem Gain, Mute/Solo, master output level, A/B loop audition, and a four-lane timeline with a moving playhead and click-to-seek. The PC audition uses the local SoundTouch AudioWorklet to preview Tempo and key independently with pitch preservation, alongside metronome, initial Count-in and section Count-in audition before export. It includes AI-estimated musical key (major/minor), manual key override, a key label after the song title and semitone transpose controls from -12 to +12 across all four stems.
- Runs PC-side librosa analysis for BPM, beat times and likely arrangement-change points; section labels and boundaries remain editable suggestions that require human verification.
- Stores the detected/selected original key, transpose semitones, beat grid, downbeat estimate, meter, section markers and per-section count-in bars in the Song Pack manifest for the iPad player. The iPad displays the current key after the song title and can transpose all four stems by one semitone per tap without changing Tempo.
- Exports an uncompressed `.stagemix` ZIP with the exact StageMixAI v1 manifest fields and `stems/{vocals,drums,bass,other}.audio` paths accepted by Live V2.34.
- Protects disk space: one separation job at a time, a 500 MB upload limit, a 1 GB free-space check before upload, and automatic cleanup of job folders older than 24 hours. Recent jobs and exported packs are retained for up to one day; copy finished Song Packs elsewhere before that period expires.
- The PC can audition Click, initial Count-in and section Count-ins while checking the mix. These cues are not baked into the four audio stems; the iPad Live player generates them during live playback from the exported BPM, beat grid, meter and section markers.

- The launcher reuses only a running server that reports the exact PC build ID included in this package. If an older StageMix version is still running on port 8765, close its terminal window and run this launcher again; it will not silently open the stale app or start a duplicate server.

## Windows setup
1. Extract this folder to a writable location.
2. Double-click `START_WINDOWS.bat`.
3. The launcher reuses the existing `.venv` environment when present. If it needs to create the environment, it uses Python 3.11 x64, checking `py -3.11` first and then a direct `python.exe` fallback. It does **not** modify Python 3.14 or other existing versions.
4. Keep at least 10 GB free on the app drive for a fresh environment. The isolated Python environment and packages are stored in the hidden `.venv` folder beside the app. The launcher preserves PyTorch's existing model-cache location so an already-downloaded HTDemucs model can be reused. It disables pip download caching to avoid keeping duplicate package archives. If the existing `.venv` already has the complete CUDA runtime, the launcher reuses it without reinstalling packages. First setup downloads PyTorch CUDA 12.1, Demucs and dependencies; the first separation also downloads the HTDemucs model. Internet access is required.
5. When the server starts, open `http://127.0.0.1:8765` in Chrome or Edge. Keep the terminal window open.
6. Use **ตรวจระบบ** and confirm PyTorch is available. Confirm whether CUDA reports true and whether the RTX GPU is named.
7. Select one original song, run AI separation, then listen to all four stems before export.
8. Export the `.stagemix` file and transfer it to iPad. Import it into StageMix AI Live V2.34.

## Python compatibility
Python 3.14 remains installed as-is. StageMix uses Python 3.11 because the pinned PyTorch 2.5.1 Windows wheels used by this build target Python 3.11 and have more predictable compatibility with Demucs 4.0.1. The launcher reuses `.venv` beside the app and does not alter global Python packages. It accepts either `py -3.11` or a direct Python 3.11 `python.exe`; it does not invoke winget.

If Python 3.11 is not installed, install Python 3.11 x64 from https://www.python.org/downloads/release/python-3119/ and run the launcher again. The launcher can use either the Python Launcher or the direct Python executable.

## GPU and performance
- The launcher requires `nvidia-smi` and installs PyTorch 2.5.1 + CUDA 12.1 wheels.
- It deliberately stops if NVIDIA tooling or CUDA PyTorch installation fails; it does not silently fall back to CPU.
- CUDA is required for this PC build. The launcher verifies `torch.cuda.is_available()` and reports the actual GPU; it stops rather than switching to CPU.
- A previous Windows PC run confirmed PyTorch 2.5.1+cu121, CUDA available, and NVIDIA GeForce RTX 4060. The user also confirmed all four stems played normally at stereo 44.1 kHz and successfully exported a 155.22 MB `.stagemix` pack. Current CI now repeats real Demucs separation, BPM/Beat Grid analysis and Song Pack export on CPU; the latest Windows CUDA package and API checks validate Windows compatibility. iPad Safari hardware import/playback still needs its own device verification.
- HTDemucs separation quality depends on the source mix and may include bleed or artifacts. Always audition stems.

## Third-party audio processing
- The bundled `vendor/soundtouch` AudioWorklet is based on `@soundtouchjs/audio-worklet` 2.1.1 (upstream SoundTouchJS, pinned source commit `d9e39a7ddcf74c7a145bbba45856f30068c82b79`). It is distributed under the Mozilla Public License 2.0. The complete license and upstream notice are included beside the bundled source in `vendor/soundtouch/`.

## Song Pack compatibility
The exporter writes:
- `manifest.json` with `format: StageMixAI`, `version: 1`, BPM, meter, count-in/click defaults and per-stem metadata.
- Four WAV payloads at `stems/vocals.audio`, `stems/drums.audio`, `stems/bass.audio`, `stems/other.audio`.

This matches the Live V2.34 pack validator and decoder. The exporter checks that stem durations differ by no more than 0.10 seconds and that sample rates match. The iPad decoder also validates WAV decoding, channels, duration, sample rate and RAM budget.

## AI arrangement analysis limits
- BPM/beat estimates can be ambiguous for half-time/double-time grooves, pickups, swing, tempo drift and songs with weak percussion.
- Chroma novelty only suggests arrangement changes. It does not reliably classify Verse, Chorus, Bridge or Solo. Review and edit each marker before export.
- The development live player routes each streaming stem through a SoundTouch AudioWorklet processor. The source element playback rate and worklet playback-rate compensation are paired so tempo can change while playing without intentionally shifting pitch. GitHub Actions now runs a WebKit browser smoke test that imports a ~155 MB four-stem pack, runs initial and section Count-ins, changes tempo by 1 BPM during playback, and confirms all four AudioWorklets. This is WebKit on a hosted runner, not a physical iPad; sound quality, long-session drift, dropouts and iPad Safari CPU/memory behavior still need device verification.

## Disk space and cleanup
- The AI workspace is stored in `stagemix-ai-studio-pc-v3/workspace` and retains source audio, normalized audio, separated WAV stems and exported Song Packs for each job.
- The PC service checks the workspace at startup and every hour. Job folders older than 24 hours are deleted automatically; active uploads and separations are excluded. Recent exports remain available for up to 24 hours, so copy each finished `.stagemix` pack to a safe location promptly.
- Before accepting a new upload, the service requires at least 1 GB free on the workspace drive, limits source uploads to 500 MB, and allows only one separation job at a time.
- The Python environment is stored in `.venv` beside the app. The launcher reuses this existing environment rather than creating a duplicate and preserves the existing PyTorch model cache. Removing `.venv` removes the StageMix-specific Python environment; it does not remove any other Python installation or the PyTorch user cache.

## Known verification limits
Automated Python compilation and JavaScript syntax checks run in GitHub Actions. The SoundTouch vendor build is also checked in CI. These checks do not prove successful installation on your specific Windows PC, actual GPU acceleration, separation quality on a full song, real-time time-stretch audio quality, multi-stem sync, or live iPad audio routing. Those require one end-to-end test after the PC app is ready.

## Current development verification
- The PC editor and API are checked in GitHub Actions for Python compilation, embedded JavaScript syntax, and a V2.34-compatible Song Pack export/validation path.
- The iPad tempo +/- controls are regression-checked to change exactly 1 BPM per click (within the active song's allowed tempo range).
- The iPad player is checked for JavaScript syntax and the SoundTouch AudioWorklet vendor build. A Playwright WebKit smoke test also exercises large Song Pack import, four AudioWorklets, BPM changes and both initial/section Count-ins. This does not replace a physical iPad Safari test.
- The iPad Setlist stores song references rather than duplicate Song Pack blobs, to avoid keeping extra copies of large audio files in JavaScript memory.
- The PC timeline shows four labeled lanes, beat/bar grid lines, section markers and shaded Count-in lead-in regions. Marker movement is snapped to the nearest bar beat.

- The iPad player temporarily locks Tempo controls while a Count-in is already running, so the scheduled click grid and the upcoming audio entry cannot drift apart.

- The PC timeline includes draggable Count-in lead-in regions: dragging left adds bars and dragging right removes bars, bounded by the preceding section marker. The timeline refreshes when marker labels or Count-in settings change.
