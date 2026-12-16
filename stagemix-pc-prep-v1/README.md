# StageMix AI — PC Song Prep V1 and iPad Player V1.6

## PC Song Prep
URL (GitHub Pages path, if Pages is enabled):
https://pachnasak1-png.github.io/Acoustic-Studio-Test/stagemix-pc-prep-v1/

Raw HTML:
https://raw.githubusercontent.com/pachnasak1-png/Acoustic-Studio-Test/main/stagemix-pc-prep-v1/index.html

Features:
- Import up to four prepared audio stems: Vocals, Drums, Bass, Other.
- Decode each selected audio file to report duration, sample rate and channel count.
- Warn if stem durations differ by more than 100 ms.
- Set title, artist/note, base BPM, target BPM, meter, count-in bars, click/count-in default levels and per-stem gain.
- Export a STORE ZIP archive with manifest.json and audio assets, using .stagemix extension.

## iPad Player V1.6
URL (GitHub Pages path, if Pages is enabled):
https://pachnasak1-png.github.io/Acoustic-Studio-Test/stagemix-ai-v1-6/

Raw HTML:
https://raw.githubusercontent.com/pachnasak1-png/Acoustic-Studio-Test/main/stagemix-ai-v1-6/index.html

V1.6 change:
- Click scheduler after Pause/Resume skips beats that have already elapsed and schedules only future beats.
- Based on StageMixAI manifest version 1; compatible with PC Song Prep V1 export structure.

## Test plan (must be performed on actual iPad)
1. On PC, export a small test pack with 2 short stems (e.g. drums + bass) and note their duration.
2. Transfer the .stagemix file to iPad.
3. Open iPad player via HTTPS and import the pack.
4. Confirm title, BPM, stem names and gain sliders load correctly.
5. Play, pause mid-beat, resume and verify click does not fire late or double.
6. Verify Click and Count-in volume sliders respond while playing.
7. Verify L/R routing physically using the chosen interface and venue routing.
8. Repeat with FM10 and XTONE separately.

## Limitations
- PC tool checks decode/duration but does not automatically align stems, split audio into stems, time-stretch or change pitch.
- The player still uses playbackRate for tempo, so pitch changes with tempo.
- PC and player tools have passed JavaScript syntax validation only. Real browser and hardware playback has not been validated yet.
- iPad Safari routing is still limited to the default stereo output as previously observed; no independent 3/4-channel or multi-interface output is claimed.
- GitHub Pages availability must be checked in repository Settings > Pages. Raw GitHub source links are not a substitute for a served HTTPS page in Safari.
