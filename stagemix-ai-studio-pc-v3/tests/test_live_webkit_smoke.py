import json
import tempfile
import threading
import wave
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


IDS = ("vocals", "drums", "bass", "other")
RATE = 44100
SECONDS = 220
FRAMES = RATE * SECONDS


def create_pack(path: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        stems = {}
        for index, stem in enumerate(IDS):
            wav_path = work / f"{stem}.wav"
            with wave.open(str(wav_path), "wb") as out:
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(RATE)
                # 220 seconds of stereo PCM silence per stem keeps the 4-stem pack near 155 MB
                # while testing that Live imports large audio Blobs without decoding them all into RAM.
                one_second = b"\x00\x00\x00\x00" * RATE
                for _ in range(SECONDS):
                    out.writeframesraw(one_second)
            stems[stem] = {
                "path": f"stems/{stem}.audio",
                "frames": FRAMES,
                "sampleRate": RATE,
                "channels": 2,
                "duration": SECONDS,
                "gain": 1,
            }

        manifest = {
            "format": "StageMixAI",
            "version": 1,
            "title": "WebKit Live Smoke Test",
            "baseBpm": 120,
            "playBpm": 120,
            "meter": 4,
            "bars": 1,
            "clickOn": False,
            "countOn": True,
            "sectionCountOn": True,
            "stems": stems,
            "analysis": {
                "bpm": 120,
                "meter": 4,
                "duration": SECONDS,
                "beatTimes": [i * 0.5 for i in range(SECONDS * 2)],
            },
            "sections": [
                {"label": "Intro", "startTime": 0, "startBeat": 0, "startBar": 1, "countInBars": 0},
                {"label": "Verse", "startTime": 7, "startBeat": 14, "startBar": 4, "countInBars": 1},
            ],
        }
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
            for stem in IDS:
                archive.write(work / f"{stem}.wav", f"stems/{stem}.audio")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def main() -> None:
    live_root = Path(__file__).resolve().parents[2] / "stagemix-ai-live-stream-v1"
    with tempfile.TemporaryDirectory() as td:
        pack_path = Path(td) / "webkit-smoke.stagemix"
        create_pack(pack_path)
        assert 150_000_000 <= pack_path.stat().st_size <= 160_000_000, pack_path.stat().st_size

        handler = partial(QuietHandler, directory=str(live_root))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        errors = []
        console_errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.webkit.launch()
                page = browser.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
                response = page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="load")
                assert response and response.status == 200
                assert page.locator("#pack").count() == 1
                storage_estimate = page.evaluate("async () => navigator.storage && navigator.storage.estimate ? await navigator.storage.estimate() : null")
                print("WEBKIT STORAGE ESTIMATE:", storage_estimate)

                page.locator("#pack").set_input_files(str(pack_path))
                try:
                    page.wait_for_function(
                        "() => { const s=document.querySelector('#importStatus').textContent; "
                        "return s.includes('นำเข้า') && !s.startsWith('นำเข้าไม่สำเร็จ:') "
                        "&& (s.includes('สำเร็จ') || s.includes('พร้อมเล่นแล้ว')); }",
                        timeout=30000,
                    )
                except Exception:
                    print("IMPORT STATUS:", page.locator("#importStatus").inner_text())
                    print("PLAY STATUS:", page.locator("#playStatus").inner_text())
                    print("PAGE ERRORS:", errors)
                    print("CONSOLE ERRORS:", console_errors)
                    raise
                import_status = page.locator("#importStatus").inner_text()
                if "ไม่สำเร็จ" in import_status:
                    print("WARN: Live playback is ready, but the browser storage quota did not accept the 155 MB library copy")
                assert page.locator("#playStatus").inner_text().find("พร้อมเล่น") >= 0
                assert page.locator("#arrangementStatus").inner_text().find("Intro") >= 0

                bpm = page.locator("#bpm")
                assert bpm.input_value() == "120"
                page.wait_for_function("!document.querySelector('#bpmUp').disabled", timeout=5000)
                page.locator("#bpmUp").click()
                assert bpm.input_value() == "121"
                page.locator("#bpmDown").click()
                assert bpm.input_value() == "120"

                page.locator("#play").click()
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('Count In · 1 ห้อง')",
                    timeout=10000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=10000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#runtime').textContent.includes('DSP ready 4/4')",
                    timeout=20000,
                )
                page.locator("#bpmUp").click()
                assert bpm.input_value() == "121"
                page.locator("#bpmDown").click()
                assert bpm.input_value() == "120"
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('Count In ก่อน Verse')",
                    timeout=15000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=10000,
                )
                page.locator("#stop").click()
                assert not errors, errors
                browser.close()
        finally:
            server.shutdown()
            server.server_close()

    print("PASS: WebKit streamed a ~155 MB four-stem Song Pack, ran initial and section Count-ins, changed tempo by 1 BPM during playback, and ran all four SoundTouch AudioWorklets")


if __name__ == "__main__":
    main()
