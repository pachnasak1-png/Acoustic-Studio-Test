import asyncio, io, json, sys, tempfile, wave, zipfile
from pathlib import Path
from starlette.datastructures import UploadFile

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


def make_pack(path: Path, bad_manifest=False):
    payload = wav_bytes()
    manifest = {
        "format": "StageMixAI", "version": 1, "title": "Existing Pack Test",
        "stems": {key: {"path": f"stems/{key}.audio"} for key in ("vocals", "drums", "bass", "other")}
    }
    if bad_manifest:
        manifest["format"] = "NotStageMix"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as pack:
        pack.writestr("manifest.json", json.dumps(manifest))
        for key in ("vocals", "drums", "bass", "other"):
            pack.writestr(f"stems/{key}.audio", payload)
    return payload


def main():
    original_work = studio.WORK
    original_jobs = dict(studio.JOBS)
    with tempfile.TemporaryDirectory() as temp:
        studio.WORK = Path(temp) / "workspace"
        studio.WORK.mkdir()
        studio.JOBS.clear()
        try:
            source = studio.WORK / "existing.stagemix"
            original_wav = make_pack(source)
            upload = UploadFile(filename="existing.stagemix", file=source.open("rb"))
            response = asyncio.run(studio.export_stems_wav(upload))
            assert response.filename == "Existing Pack Test-Stems-WAV.zip"
            with zipfile.ZipFile(response.path) as result:
                assert set(result.namelist()) == {
                    "Vocals.wav", "Drums.wav", "Bass.wav", "Other.wav"
                }
                for name in result.namelist():
                    data = result.read(name)
                    assert data == original_wav
                    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
            job_id = Path(response.path).parent.name
            assert job_id in studio.JOBS and studio.JOBS[job_id]["state"] == "done"
            if response.background:
                asyncio.run(response.background())
            assert not Path(response.path).exists()
            bad = studio.WORK / "bad.stagemix"
            make_pack(bad, bad_manifest=True)
            try:
                asyncio.run(studio.export_stems_wav(
                    UploadFile(filename="bad.stagemix", file=bad.open("rb"))
                ))
                raise AssertionError("Unsupported pack format was accepted")
            except studio.HTTPException as exc:
                assert exc.status_code == 422
            print("PASS: Existing Song Pack extracts four byte-identical WAVs; invalid manifest rejected")
        finally:
            studio.WORK = original_work
            studio.JOBS.clear()
            studio.JOBS.update(original_jobs)


if __name__ == "__main__":
    main()
