import json
import os
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/api/ping":
            self.send_error(404)
            return
        payload = json.dumps({"ok": bool(self.server.health_ok), "build": self.server.build}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


def run_launcher(test_root: Path, system_root: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PATH"] = str(Path(system_root) / "System32")
    env["STAGEMIX_TEST_NO_BROWSER"] = "1"
    cmd = Path(system_root) / "System32" / "cmd.exe"
    return subprocess.run(
        [str(cmd), "/d", "/c", "START_WINDOWS.bat"],
        cwd=test_root, env=env, input="", capture_output=True, text=True, timeout=12
    )


def main():
    source = Path(__file__).resolve().parents[1] / "START_WINDOWS.bat"
    system_root = os.environ["SystemRoot"]
    server = ThreadingHTTPServer(("127.0.0.1", 8765), HealthHandler)
    server.health_ok = True
    server.build = "StageMix-PC-V3-20261219-SECTION-COUNTIN-5"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix="StageMixPortReuse_") as td:
            root = Path(td)
            shutil.copy2(source, root / "START_WINDOWS.bat")

            reused = run_launcher(root, system_root)
            output = reused.stdout + reused.stderr
            assert reused.returncode == 0, output
            assert "An existing StageMix server is already running" in output, output
            assert not (root / ".venv").exists(), "Existing server check created an unnecessary virtual environment"

            server.build = "StageMix-PC-V3-previous"
            stale = run_launcher(root, system_root)
            stale_output = stale.stdout + stale.stderr
            assert stale.returncode != 0, stale_output
            assert "incompatible StageMix version" in stale_output, stale_output
            assert not (root / ".venv").exists(), "Stale server check created an unnecessary virtual environment"

            server.health_ok = False
            occupied = run_launcher(root, system_root)
            output = occupied.stdout + occupied.stderr
            assert occupied.returncode != 0, output
            assert "Port 8765 is already in use by another or incompatible StageMix version" in output, output
            assert not (root / ".venv").exists(), "Occupied port check created an unnecessary virtual environment"
        print("PASS: Windows launcher reuses matching StageMix builds and refuses stale/unrelated port conflicts without creating a venv")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


if __name__ == "__main__":
    main()
