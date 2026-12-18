import math
import tempfile
import wave
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analyzer import analyze_song


def make_click_mix(path: Path, bpm: float, meter: int, seconds: float = 20.0, rate: int = 22050) -> None:
    """Create a deterministic pulse with kick on every beat and backbeat accents."""
    total = int(seconds * rate)
    audio = np.zeros(total, dtype=np.float32)
    beat_seconds = 60.0 / bpm
    beat_index = 0
    while beat_index * beat_seconds < seconds:
        at = 0.17 + beat_index * beat_seconds
        start = int(at * rate)
        if start < total:
            length = min(int(0.11 * rate), total - start)
            t = np.arange(length, dtype=np.float32) / rate
            frequency = 105.0 if beat_index % meter == 0 else 850.0 if beat_index % meter in (1, 3) else 620.0
            envelope = np.exp(-t * (28.0 if frequency < 200 else 42.0))
            audio[start:start + length] += (0.55 if beat_index % meter == 0 else 0.24) * np.sin(2 * math.pi * frequency * t) * envelope
        beat_index += 1
    # Add a quiet tonal bed and deterministic low-level noise so the test is not
    # merely an isolated click track.
    t = np.arange(total, dtype=np.float32) / rate
    audio += 0.025 * np.sin(2 * math.pi * 110.0 * t)
    rng = np.random.default_rng(1234)
    audio += rng.normal(0.0, 0.001, total).astype(np.float32)
    audio = np.clip(audio, -0.95, 0.95)
    pcm = (audio * 32767).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm.tobytes())


def main() -> None:
    cases = [(60, 4, False), (72, 4, False), (84, 4, False), (90, 4, False),
             (100, 4, False), (110, 4, False), (120, 4, False), (128, 4, False),
             (140, 4, False), (160, 4, False), (180, 4, True), (200, 4, True),
             (90, 3, False), (120, 3, False)]
    with tempfile.TemporaryDirectory(prefix="StageMixBPM_") as td:
        root = Path(td)
        for bpm, meter, expect_doubled in cases:
            source = root / f"pulse_{bpm}_{meter}.wav"
            make_click_mix(source, bpm, meter)
            result = analyze_song(str(source), meter)
            detected = float(result["bpm"])
            tracker = float(result["tempoTrackerBpm"])
            candidate = result.get("tempoDoubleCandidateBpm")
            if expect_doubled:
                assert candidate is not None and abs(float(candidate) - bpm) <= max(2.5, bpm * 0.025), {
                    "expectedDoubleTimeCandidate": bpm, "candidate": candidate,
                    "trackerBpm": tracker, "detectedBpm": detected,
                }
                assert abs(detected - tracker) < 0.01, result
            else:
                assert candidate is None, {
                    "unexpectedDoubleTimeCandidate": candidate,
                    "expectedBpm": bpm, "detectedBpm": detected,
                }
                assert abs(detected - bpm) <= max(2.5, bpm * 0.025), {
                    "expectedBpm": bpm, "detectedBpm": detected,
                    "trackerBpm": tracker, "meter": meter,
                    "tempoConfidence": result.get("tempoConfidence"),
                }
            beat_times = np.asarray(result["beatTimes"], dtype=np.float64)
            intervals = np.diff(beat_times)
            assert len(intervals) >= 8
            assert np.isfinite(intervals).all() and (intervals > 0).all(), intervals
            assert abs(60.0 / float(np.median(intervals)) - detected) < 0.15
            suffix = f" · alternative {float(candidate):.2f} BPM (x2)" if candidate is not None else ""
            print(f"PASS BPM {bpm} / {meter}/4 -> {detected:.2f} BPM{suffix}")
    print(f"PASS: {len(cases)} synthetic BPM analysis cases")


if __name__ == "__main__":
    main()
