Acoustic Studio V3.5 - Explicit Audio Input Selection
Separate deployment folder: /v3-5-input-select/
Based on V3.1 DSP. Older versions remain unchanged.
Workflow: grant microphone permission temporarily, stop that stream, enumerate inputs, select a device, then request its exact deviceId. No silent fallback to iPad microphone. Actual track label/deviceId is displayed and mismatched IDs are rejected.
Limitation: Safari can only select devices exposed by iPadOS enumerateDevices/getUserMedia. Not yet hardware-verified.
URL: https://pachnasak1-png.github.io/Acoustic-Studio-Test/v3-5-input-select/
