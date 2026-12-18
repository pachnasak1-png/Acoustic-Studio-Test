import math
import sys
import tempfile
import wave
import zipfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def make_test_mix(path: Path, seconds: int = 12, rate: int = 44100) -> None:
    t = np.arange(seconds * rate, dtype=np.float32) / rate
    bass = 0.18 * np.sin(2 * math.pi * 55 * t)
    guitar = 0.10 * np.sin(2 * math.pi * 220 * t)
    vocal_tone = 0.08 * np.sin(2 * math.pi * (440 + 8 * np.sin(2 * math.pi * 0.4 * t)) * t)
    kick = np.zeros_like(t)
    for beat in np.arange(0.2, seconds, 0.5):
        idx = int(beat * rate)
        end = min(len(t), idx + int(0.12 * rate))
        if end > idx:
            local = np.arange(end - idx, dtype=np.float32) / rate
            kick[idx:end] += 0.35 * np.sin(2 * math.pi * (90 - 50 * local / 0.12) * local) * np.exp(-local * 28)
    mix = np.clip(bass + guitar + vocal_tone + kick, -0.95, 0.95)
    stereo = np.stack([mix, mix], axis=1)
    pcm = (stereo * 32767).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm.tobytes())


def main() -> None:
    job_id = "cpu-smoke-test"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        source = root / "synthetic_mix.wav"
        make_test_mix(source)
        studio.JOBS[job_id] = {"state": "queued", "progress": "CPU integration test", "folder": str(root)}
        studio.run_separation(job_id, source, root)
        job = studio.JOBS[job_id]
        assert job["state"] == "done", job.get("error") or job.get("progress")
        assert job.get("device") == "cpu", job.get("device")
        assert set(job["stems"]) == {"vocals", "drums", "bass", "other"}
        for stem, filename in job["stems"].items():
            path = Path(filename)
            assert path.is_file() and path.stat().st_size > 44, stem
            info = studio.wav_info(path)
            assert info["channels"] == 2 and info["sampleRate"] == 44100, (stem, info)
            assert abs(info["duration"] - 12) < 0.03, (stem, info)

        analysis = studio.analyze_song(str(root / "source_normalized.wav"), 4)
        assert 40 <= analysis["bpm"] <= 240
        # This fixture has an explicit kick on every 0.5-second beat: 120 BPM.
        # A generic in-range assertion would allow a half/double-time regression to pass.
        assert abs(float(analysis["bpm"]) - 120.0) <= 5.0, analysis["bpm"]
        assert len(analysis["beatTimes"]) >= 8
        assert analysis["meter"] == 4

        pack = studio.export_pack(job_id, {
            "title": "Demucs CPU Smoke Test",
            "baseBpm": 120,
            "playBpm": 120,
            "meter": 4,
            "bars": 2,
            "analysis": analysis,
            "sections": analysis["sections"],
            "gains": {key: 1 for key in ("vocals", "drums", "bass", "other")},
        })
        with zipfile.ZipFile(pack.path) as archive:
            names = set(archive.namelist())
            assert names == {
                "manifest.json",
                "stems/vocals.audio",
                "stems/drums.audio",
                "stems/bass.audio",
                "stems/other.audio",
            }, names
            import json
            manifest = json.loads(archive.read("manifest.json"))
            assert 40 <= manifest["analysis"]["bpm"] <= 240
            assert len(manifest["analysis"]["beatTimes"]) >= 8
            assert manifest["meter"] == 4
        studio.JOBS.pop(job_id, None)
        print("PASS: HTDemucs produced four aligned stems; BPM/Beat Grid analysis and Song Pack export passed")


if __name__ == "__main__":
    main()
