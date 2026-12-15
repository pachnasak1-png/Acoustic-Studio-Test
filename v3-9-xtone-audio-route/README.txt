Acoustic Studio v3.9 — XTONE Audio Route
- Separate build; v1–v3.8 remain unchanged.
- Restores the exact capture constraints used by the earlier iPad prototype: exact selected device plus echoCancellation:false, noiseSuppression:false, autoGainControl:false, and ideal mono.
- Requests navigator.audioSession.type = 'play-and-record' only when the browser exposes AudioSession API; reports whether this request is available.
- Keeps fresh AudioContext lifecycle and the existing DSP chain.
- Important platform limit: Safari Web Audio cannot universally force a specific output device. Actual playback routing remains controlled by iPadOS; the page reports this instead of claiming XTONE output is guaranteed.
- Device ID/track label still do not prove physical signal origin. Hardware verification is required.
