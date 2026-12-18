import asyncio
import json
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from fastapi import HTTPException
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def make_wav(path: Path, seconds=5, rate=44100):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(4 * rate * seconds))


def main():
    original_work = studio.WORK
    original_jobs = dict(studio.JOBS)
    try:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            studio.WORK = root / "workspace"
            studio.WORK.mkdir()
            stems = {}
            for key in ("vocals", "drums", "bass", "other"):
                path = root / f"{key}.wav"
                make_wav(path)
                stems[key] = str(path)
            source_job = "pack-roundtrip-source"
            studio.JOBS[source_job] = {
                "state": "done", "folder": str(root), "stems": stems,
                "infos": {key: studio.wav_info(Path(path)) for key, path in stems.items()}
            }
            analysis = {
                "bpm": 120, "meter": 4, "duration": 5.0, "firstBeatTime": 0.1,
                "downbeatOffset": 0.1, "beatTimes": [round(0.1 + i * 0.5, 4) for i in range(10)]
            }
            pack = studio.export_pack(source_job, {
                "title": "Pack Reopen Test", "baseBpm": 120, "playBpm": 96,
                "meter": 4, "bars": 2, "key": "C", "keyMode": "major",
                "transposeSemitones": 2, "songStartSeconds": 0.2,
                "analysis": analysis,
                "sections": [
                    {"id": "intro", "label": "Intro", "startTime": 0.1, "startBeat": 0, "startBar": 1, "countInBars": 0},
                    {"id": "solo-return", "label": "After Solo", "startTime": 4.1, "startBeat": 8, "startBar": 3, "countInBars": 1}
                ],
                "gains": {"vocals": 0.8, "drums": 0.9, "bass": 1.0, "other": 0.7}
            })
            with zipfile.ZipFile(pack.path) as archive:
                assert set(archive.namelist()) == {
                    "manifest.json", "stems/vocals.audio", "stems/drums.audio",
                    "stems/bass.audio", "stems/other.audio"
                }
            with Path(pack.path).open("rb") as stream:
                upload = UploadFile(filename="reopen.stagemix", file=stream)
                result = asyncio.run(studio.import_pack(upload))
            imported = studio.JOBS[result["jobId"]]
            assert imported["state"] == "done"
            assert imported["device"] == "pack"
            assert set(imported["stems"]) == {"vocals", "drums", "bass", "other"}
            assert result["manifest"]["baseBpm"] == 120
            assert result["manifest"]["playBpm"] == 96
            assert result["manifest"]["key"] == "C"
            assert result["manifest"]["transposeSemitones"] == 2
            assert result["manifest"]["stems"]["vocals"]["gain"] == 0.8
            assert Path(imported["source"]).is_file()

            malformed = root / "malformed.stagemix"
            with zipfile.ZipFile(pack.path, "r") as original, zipfile.ZipFile(malformed, "w") as damaged:
                for name in original.namelist():
                    content = original.read(name)
                    if name == "manifest.json":
                        manifest = json.loads(content.decode("utf-8"))
                        manifest["sections"] = [None]
                        content = json.dumps(manifest).encode("utf-8")
                    damaged.writestr(name, content)
            with malformed.open("rb") as stream:
                try:
                    asyncio.run(studio.import_pack(UploadFile(filename="bad.stagemix", file=stream)))
                    raise AssertionError("Malformed section record was accepted")
                except HTTPException as exc:
                    assert exc.status_code == 422, exc.status_code
            malformed_time = root / "malformed-time.stagemix"
            with zipfile.ZipFile(pack.path, "r") as original, zipfile.ZipFile(malformed_time, "w") as damaged:
                for name in original.namelist():
                    content = original.read(name)
                    if name == "manifest.json":
                        manifest = json.loads(content.decode("utf-8"))
                        manifest["sections"][1]["startTime"] = float("nan")
                        content = json.dumps(manifest).encode("utf-8")
                    damaged.writestr(name, content)
            with malformed_time.open("rb") as stream:
                try:
                    asyncio.run(studio.import_pack(UploadFile(filename="bad-time.stagemix", file=stream)))
                    raise AssertionError("Non-finite section time was accepted")
                except HTTPException as exc:
                    assert exc.status_code == 422, exc.status_code
            print("PASS: StageMix Pack round trip, metadata restore, and malformed Section rejection")
    finally:
        studio.WORK = original_work
        studio.JOBS.clear()
        studio.JOBS.update(original_jobs)
        studio.CANCEL_EVENTS.clear()
        studio.JOB_PROCESSES.clear()


if __name__ == "__main__":
    main()
