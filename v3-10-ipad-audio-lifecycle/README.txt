Acoustic Studio v3.10 — iPad Audio Lifecycle
- Separate build; does not overwrite V1–V3.9.
- Restores the earlier prototype's critical order: create/resume AudioContext before any getUserMedia call.
- Input discovery creates/resumes AudioContext before opening the temporary permission stream; then enumerates inputs while permission is active.
- The same AudioContext is retained for the selected XTONE capture.
- Uses exact selected deviceId, disables echoCancellation/noiseSuppression/autoGainControl, requests ideal mono, and retries without channelCount if WebKit rejects that constraint.
- Stop suspends and reuses AudioContext instead of closing it.
- Removes the experimental navigator.audioSession type override; the earlier prototype did not use it.
- Unique service-worker cache; earlier version caches are preserved.
- Source comparison gives a concrete reason for this build, but it is not physically validated on iPad + XTONE. A matching Device ID does not prove the physical input signal.