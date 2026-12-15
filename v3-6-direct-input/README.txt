Acoustic Studio v3.6 — Direct Input
- Built from v3.5 DSP; v1–v3.5 remain unchanged.
- Input acquisition reverted to the minimal deviceId-exact request used by the earlier iPad prototype.
- The Detect button only enumerates devices; it no longer opens and stops a temporary default microphone stream.
- Removed channelCount, echoCancellation, noiseSuppression, and autoGainControl constraints from the input request.
- AudioContext is created after the selected input stream is acquired, matching the earlier prototype.
- This is a browser-side routing regression test, not a claim of confirmed hardware success.
