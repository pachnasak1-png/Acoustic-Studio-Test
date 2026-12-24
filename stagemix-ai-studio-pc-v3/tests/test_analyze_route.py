import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio


def main():
    job_id = "analyzetest"
    with tempfile.TemporaryDirectory() as td:
        source = Path(td) / "source_normalized.wav"
        source.write_bytes(b"test")
        studio.JOBS[job_id] = {
            "state": "done",
            "folder": td,
        }
        original = studio.analyze_song
        try:
            # Deliberately accept only the analyzer's supported arguments.
            def fake_analyze_song(path, meter):
                assert path == str(source)
                assert meter == 4
                return {"bpm": 120, "meter": meter}

            studio.analyze_song = fake_analyze_song
            result = studio.analyze_job(job_id, {"meter": 4})
            assert result == {"bpm": 120, "meter": 4}
        finally:
            studio.analyze_song = original
            studio.JOBS.pop(job_id, None)

    print("PASS: analyze route calls analyzer with supported signature")


if __name__ == "__main__":
    main()
