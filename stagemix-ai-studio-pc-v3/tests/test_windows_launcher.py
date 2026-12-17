from pathlib import Path

launcher = Path(__file__).resolve().parents[1] / "START_WINDOWS.bat"
source = launcher.read_text(encoding="utf-8")
assert 'set "VENV=%~dp0.runtime"' in source
assert 'set "TORCH_HOME=%VENV%\\torch-cache"' in source
assert 'set "PIP_NO_CACHE_DIR=1"' in source
assert "pip install --no-cache-dir" in source
assert "p.free>=10*1024**3" in source
assert "%%.1f GB" in source and "%% (p.free/1024**3)" in source
assert "shutil.disk_usage('.')" in source
assert 'set "PY_CMD=python"' in source and 'set "PY_CMD=py -3.11"' in source
assert "C:\\SMV3" not in source
assert "\\x27" not in source
print("PASS: Windows launcher keeps runtime/cache local, checks free space, and disables pip cache")
