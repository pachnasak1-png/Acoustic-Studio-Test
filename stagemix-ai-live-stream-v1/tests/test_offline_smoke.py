from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading

from playwright.sync_api import sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    handler = partial(QuietHandler, directory=str(repo_root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    browser = None
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(service_workers="allow")
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            url = f"http://127.0.0.1:{server.server_port}/stagemix-ai-live-stream-v1/"
            response = page.goto(url, wait_until="load")
            assert response and response.status == 200
            page.wait_for_function(
                "navigator.serviceWorker.controller !== null",
                timeout=20000,
            )
            page.wait_for_function(
                "document.querySelector('#offlineStatus').textContent.includes('พร้อมใช้งานออฟไลน์')",
                timeout=20000,
            )
            assert page.locator("#tracks .track").count() == 4

            cached = page.evaluate("""async () => {
                const names = await caches.keys();
                const name = names.find(x => x.startsWith('stagemix-live-shell-'));
                if (!name) return {name: null, urls: []};
                const cache = await caches.open(name);
                return {name, urls: (await cache.keys()).map(x => new URL(x.url).pathname)};
            }""")
            assert cached["name"], "Live shell cache was not installed"
            for suffix in (
                "/stagemix-ai-live-stream-v1/index.html",
                "/stagemix-ai-live-stream-v1/manifest.webmanifest",
                "/stagemix-ai-live-stream-v1/vendor/soundtouch/index.js",
                "/stagemix-ai-live-stream-v1/vendor/soundtouch/processOffline.js",
                "/stagemix-ai-live-stream-v1/vendor/soundtouch/SoundTouchNode.js",
                "/stagemix-ai-live-stream-v1/vendor/soundtouch/constants.js",
                "/stagemix-ai-live-stream-v1/vendor/soundtouch/soundtouch-processor.js",
            ):
                assert any(path.endswith(suffix) for path in cached["urls"]), (suffix, cached)

            context.set_offline(True)
            offline_response = page.goto(url, wait_until="load", timeout=20000)
            assert offline_response and offline_response.status == 200
            assert page.title() == "StageMix Live Stream"
            assert page.locator("#tracks .track").count() == 4
            assert page.locator("#pack").count() == 1
            worklet_loaded = page.evaluate("""async () => {
                const context = new AudioContext();
                try {
                    await context.audioWorklet.addModule("./vendor/soundtouch/soundtouch-processor.js");
                    return true;
                } finally {
                    await context.close();
                }
            }""")
            assert worklet_loaded, "SoundTouch AudioWorklet did not load while offline"
            assert not errors, errors
            print("PASS: Live service worker caches the app and SoundTouch worklet, then reloads and loads DSP fully offline")
            await context.close()
    finally:
        if browser:
            browser.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
