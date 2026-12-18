import io
import sys
import tempfile
import wave
from pathlib import Path

from fastapi import HTTPException
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def main():
    job_id = "cancel-test"
    studio.JOBS[job_id] = {"state": "running", "progress": "test"}
    studio.CANCEL_EVENTS[job_id] = __import__("threading").Event()
    result = studio.cancel_job(job_id)
    assert result["state"] == "cancelling"
    assert studio.CANCEL_EVENTS[job_id].is_set()
    assert studio.JOBS[job_id]["state"] == "cancelling"
    studio.JOBS.pop(job_id, None)
    studio.CANCEL_EVENTS.pop(job_id, None)

    studio.JOBS[job_id] = {"state": "done", "folder": "unused"}
    try:
        studio.analyze_job(job_id, {"meter": "not-a-meter"})
        raise AssertionError("Malformed meter was accepted")
    except HTTPException as exc:
        assert exc.status_code == 400, exc.status_code
    studio.JOBS.pop(job_id, None)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        good = root / "good.wav"
        with wave.open(str(good), "wb") as wav:
            wav.setnchannels(2)
            wav.setsampwidth(2)
            wav.setframerate(44100)
            wav.writeframes(b"\\0\\0" * 2 * 44100)
        infos = studio.validated_wav_infos({"vocals": good})
        assert infos["vocals"]["sampleRate"] == 44100
        bad = root / "not_really_wav.wav"
        bad.write_bytes(b"this is not a valid wave file" * 4)
        try:
            studio.validated_wav_infos({"drums": bad})
            raise AssertionError("Malformed WAV was accepted")
        except HTTPException as exc:
            assert exc.status_code == 400, exc.status_code

    print("PASS: cancellation request, malformed meter validation, and WAV file validation")


if __name__ == "__main__":
    main()
