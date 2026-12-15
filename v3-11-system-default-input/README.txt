Acoustic Studio PWA Prototype v3.11 — System-default Input

Purpose
- Restore the earlier iPadOS system-default getUserMedia capture path as the recommended first choice.
- Keep explicit Audio Input selection available for comparison.
- Preserve V1–V3.10; this is a new isolated folder/version.

Audio behavior
- Input menu begins with “ใช้ Input เริ่มต้นของ iPadOS (แนะนำ)”.
- Choosing that option calls getUserMedia with audio constraints but no deviceId.
- Choosing a named input requests that exact deviceId; failure does not silently fall back to another microphone.
- AudioContext is created/resumed before getUserMedia, matching V3.1 lifecycle.
- Output remains controlled by iPadOS audio routing; the web app cannot force an output device on iPadOS Safari.

Validation
- JavaScript syntax checked locally before commit.
- GitHub Pages deployment and physical iPad + XTONE behavior must still be verified separately.
