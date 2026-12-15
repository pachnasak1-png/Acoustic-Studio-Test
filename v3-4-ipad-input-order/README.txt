# Acoustic Studio v3.4 — iPad Input Order Test

Separate version based on v3.3. Does not modify v3.1, v3.2 diagnostic, or v3.3.

## Single change
- Requests the iPadOS/WebKit system audio input with getUserMedia BEFORE creating or resuming AudioContext.
- This matches the order used by the earlier iPad audio test file that was previously used successfully.
- V3.3 created/resumed AudioContext before getUserMedia. This ordering difference is the hypothesis being tested; it is not yet proven to be the cause.
- No explicit deviceId selection; the browser uses the active system input route.
- DSP graph and controls are otherwise preserved from V3.1/V3.3.

## Status
- Source copied from the deployed V3.3 and startup order changed.
- Static source checks and repository readback performed.
- Not tested on physical iPad/XTONE by the assistant.
