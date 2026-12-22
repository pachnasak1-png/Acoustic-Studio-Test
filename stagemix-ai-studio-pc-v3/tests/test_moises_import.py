import asyncio, io, json, tempfile, wave, zipfile
from pathlib import Path
from starlette.datastructures import UploadFile

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def wav_bytes(seconds=2, rate=44100):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"\0\0" * 2 * rate * seconds)
    return stream.getvalue()


def main():
    original_work = studio.WORK
    original_jobs = dict(studio.JOBS)
    with tempfile.TemporaryDirectory() as temp:
        studio.WORK = Path(temp) / "workspace"
        studio.WORK.mkdir()
        try:
            files = {
                key: UploadFile(filename=f"song_{key}.wav", file=io.BytesIO(wav_bytes()))
                for key in ("vocals", "drums", "bass", "other")
            }
            result = asyncio.run(studio.import_moises(**files))
            job_id = result["jobId"]
            job = studio.JOBS[job_id]
            assert job["state"] == "done"
            assert job["device"] == "external"
            assert set(job["stems"]) == {"vocals", "drums", "bass", "other"}
            assert all(studio.wav_info(Path(job["stems"][key]))["sampleRate"] == 44100
                       for key in job["stems"])
            waveform = studio.get_waveform(job_id, "vocals")
            assert waveform["stem"] == "vocals" and len(waveform["peaks"]) > 0, waveform
            response = studio.export_pack(job_id, {
                "title": "External Stem Import Test", "baseBpm": 120, "playBpm": 120,
                "meter": 4, "bars": 2, "gains": {}, "startVoiceOn": False
            })
            with zipfile.ZipFile(response.path) as pack:
                manifest = json.loads(pack.read("manifest.json"))
                assert manifest["format"] == "StageMixAI"
                assert manifest["songStartSeconds"] == 0
                assert manifest["startVoiceOn"] is False
                assert set(manifest["stems"]) == {"vocals", "drums", "bass", "other"}
                assert all(pack.read(manifest["stems"][key]["path"])[:4] == b"RIFF"
                           for key in manifest["stems"])
            print("PASS: External four-WAV import, WAV normalization, analysis mix and Live Song Pack export")
        finally:
            studio.WORK = original_work
            studio.JOBS.clear()
            studio.JOBS.update(original_jobs)


if __name__ == "__main__":
    main()
