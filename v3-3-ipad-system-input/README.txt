# Acoustic Studio v3.3 — iPad System Input

Separate version based on v3.1. Does not modify v3.1 or v3.2 diagnostic.

## Input-routing change
- Restores the original iPad test capture pattern: getUserMedia with audio processing constraints disabled.
- Does not enumerate/select an input and does not pass an explicit deviceId.
- Lets iPadOS/WebKit provide the current system audio input, including a connected USB audio interface when it is the active system route.
- Displays the active MediaStreamTrack label when available.

## Preserved
- v3.1 DSP graph, controls, presets, IR handling, and processing are carried over unchanged.
- Separate PWA manifest and service-worker cache: acoustic-studio-v3-3.

## Validation
Code restoration only. Actual XTONE input and latency must be confirmed on the user's iPad. The web app cannot force iPadOS to select USB input if the operating system does not route it there.
