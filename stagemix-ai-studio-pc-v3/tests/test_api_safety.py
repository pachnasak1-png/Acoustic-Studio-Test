import io
import os
import sys
import tempfile
import threading
import wave
from pathlib import Path

from fastapi import HTTPException
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def main():
    assert studio.ping()["ok"] is True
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

    # Rhythm analysis must remain available when no drum stem exists.
    with tempfile.TemporaryDirectory(prefix="StageMixNoDrums_") as td:
        root = Path(td)
        source = root / "source_normalized.wav"
        source.write_bytes(b"test source")
        original_analyzer = studio.analyze_song
        captured = {}
        def fake_analyzer(path, meter, rhythm_paths=None):
            captured["path"] = path
            captured["meter"] = meter
            captured["rhythm_paths"] = rhythm_paths
            return {"rhythmSources": ["full_mix"] + list((rhythm_paths or {}).keys())}
        studio.analyze_song = fake_analyzer
        studio.JOBS[job_id] = {"state": "done", "folder": str(root), "stems": {}}
        try:
            result = studio.analyze_job(job_id, {"meter": 4})
            assert result["rhythmSources"] == ["full_mix"], result
            assert captured["rhythm_paths"] == {}, captured
            # A bass-only stem is useful evidence; it must not require drums.
            bass = root / "bass.wav"
            bass.write_bytes(b"optional bass stem")
            studio.JOBS[job_id]["stems"] = {"bass": str(bass)}
            result = studio.analyze_job(job_id, {"meter": 4})
            assert result["rhythmSources"] == ["full_mix", "bass"], result
            assert captured["rhythm_paths"] == {"bass": str(bass)}, captured
        finally:
            studio.analyze_song = original_analyzer
            studio.JOBS.pop(job_id, None)

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        process_job = "cancel-process-test"
        cancel_event = threading.Event()
        studio.CANCEL_EVENTS[process_job] = cancel_event
        timer = threading.Timer(0.25, cancel_event.set)
        timer.start()
        try:
            studio.run_cancellable_process(
                process_job, [sys.executable, "-c", "import time; time.sleep(30)"],
                env=os.environ.copy(), cwd=str(Path(__file__).resolve().parents[1]),
                log_path=root / "cancel-process.log"
            )
            raise AssertionError("Cancellable process ignored cancellation")
        except InterruptedError:
            pass
        finally:
            timer.join()
            studio.CANCEL_EVENTS.pop(process_job, None)
        assert process_job not in studio.JOB_PROCESSES, "Cancelled subprocess remained registered"
        good = root / "good.wav"
        with wave.open(str(good), "wb") as wav:
            wav.setnchannels(2)
            wav.setsampwidth(2)
            wav.setframerate(44100)
            wav.writeframes(bytes(4 * 44100))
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
