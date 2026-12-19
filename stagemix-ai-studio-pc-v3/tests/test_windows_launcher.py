from pathlib import Path

launcher = Path(__file__).resolve().parents[1] / "START_WINDOWS.bat"
source = launcher.read_text(encoding="utf-8")
assert 'set "VENV=%~dp0.venv"' in source
assert "TORCH_HOME" not in source
assert 'set "PIP_NO_CACHE_DIR=1"' in source
assert "pip install --no-cache-dir" in source
assert "p.free>=10*1024**3" in source
assert "%%.1f GB" in source and "%% (p.free/1024**3)" in source
assert "shutil.disk_usage('.')" in source
assert 'set "PY_CMD=python"' in source and 'set "PY_CMD=py -3.11"' in source
assert "C:\\SMV3" not in source
assert "\\x27" not in source
assert "/api/ping" in source and "Invoke-RestMethod" in source
assert "StageMix-PC-V3-20261219-SECTION-COUNTIN-5" in source
assert "incompatible StageMix version" in source
assert "curl.exe" in source and "--max-time 2" in source
assert "System.Net.Sockets.TcpClient" in source and "goto :port_in_use" in source
assert "STAGEMIX_TEST_NO_BROWSER" in source
print("PASS: Windows launcher keeps runtime/cache local, checks free space, and disables pip cache")
