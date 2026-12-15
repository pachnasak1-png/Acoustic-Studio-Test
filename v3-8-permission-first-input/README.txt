Acoustic Studio v3.8 — Permission-first Input
- Separate test build. All earlier versions are preserved.
- Input detection first requests temporary microphone permission, then enumerates audio inputs so Safari can expose device IDs.
- The temporary permission stream is stopped before the selected exact device is opened.
- Start rejects an empty device ID instead of silently opening the default input.
- Device ID metadata is not proof of the physical audio signal source; XTONE signal routing still requires hardware testing.
- Based on v3.7 DSP and fresh AudioContext lifecycle.
