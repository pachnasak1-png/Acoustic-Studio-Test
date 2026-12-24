from __future__ import annotations
import json, math, os, re, shutil, struct, subprocess, sys, threading, time, uuid, wave, zipfile
from pathlib import Path
from typing import Any
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from analyzer import analyze_song

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "workspace"
WORK.mkdir(exist_ok=True)
JOBS: dict[str, dict[str, Any]] = {}
CANCEL_EVENTS: dict[str, threading.Event] = {}
JOB_PROCESSES: dict[str, subprocess.Popen] = {}
LOCK = threading.Lock()
JOB_RETENTION_SECONDS = 24 * 60 * 60
MIN_FREE_DISK_BYTES = 1024 * 1024 * 1024
APP_BUILD_ID = "StageMix-PC-V3-20261223-COUNTING-PACK-1"
app = FastAPI(title="StageMix AI Studio PC")
app.mount("/assets", StaticFiles(directory=str(ROOT / "assets")), name="assets") if (ROOT / "assets").exists() else None
app.mount("/vendor", StaticFiles(directory=str(ROOT / "vendor")), name="vendor") if (ROOT / "vendor").exists() else None

def cleanup_old_jobs():
    """Remove expired job folders; never touch a job still active in this process."""
    cutoff = time.time() - JOB_RETENTION_SECONDS
    with LOCK:
        active_ids = {job_id for job_id, job in JOBS.items()
                      if job.get("state") in {"uploading", "queued", "running", "cancelling"}}
    for folder in WORK.iterdir():
        if not folder.is_dir() or not re.fullmatch(r"[0-9a-f]{12}", folder.name):
            continue
        try:
            if folder.stat().st_mtime >= cutoff or folder.name in active_ids:
                continue
            shutil.rmtree(folder, ignore_errors=True)
            with LOCK:
                JOBS.pop(folder.name, None)
        except OSError:
            continue

# After a server restart no in-memory job can be resumed. Keep recent work for
# one day so a just-exported pack can be downloaded again, then reclaim the space.
cleanup_old_jobs()

def cleanup_scheduler():
    """Reclaim expired workspace folders periodically while the server is running."""
    while True:
        time.sleep(60 * 60)
        try:
            cleanup_old_jobs()
        except Exception:
            # Cleanup must never stop the API or an active separation worker.
            continue

threading.Thread(target=cleanup_scheduler, name="stagemix-workspace-cleanup", daemon=True).start()

def safe_name(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9ก-๙ _.-]", "_", s).strip(" ._")
    return (s[:70] or "song")

def wav_info(p: Path):
    with wave.open(str(p), "rb") as w:
        return {"duration": round(w.getnframes()/w.getframerate(), 6), "sampleRate": w.getframerate(),
                "channels": w.getnchannels(), "frames": w.getnframes()}

def validated_wav_infos(paths: dict[str, Path]) -> dict[str, dict[str, Any]]:
    try:
        infos = {key: wav_info(path) for key, path in paths.items()}
    except (wave.Error, EOFError, OSError, ZeroDivisionError, struct.error, ValueError) as exc:
        raise HTTPException(400, "ไฟล์ Stem ต้องเป็น WAV ที่อ่านได้และมีข้อมูลเสียงครบถ้วน") from exc
    if any(info["frames"] <= 0 or info["sampleRate"] <= 0 or info["channels"] <= 0
           for info in infos.values()):
        raise HTTPException(400, "ไฟล์ Stem มีข้อมูล WAV ไม่สมบูรณ์หรือไม่มีเสียง")
    return infos


def run_cancellable_process(job_id: str, command: list[str], *, env: dict[str, str], cwd: str, log_path: Path) -> tuple[int, str]:
    """Run FFmpeg or Demucs with one cancellation path and bounded process cleanup."""
    cancel_event = CANCEL_EVENTS.get(job_id)
    if cancel_event is None or cancel_event.is_set():
        raise InterruptedError("ผู้ใช้ยกเลิกงาน")
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, text=True, cwd=cwd, env=env)
        with LOCK:
            JOB_PROCESSES[job_id] = proc
        try:
            while proc.poll() is None:
                if cancel_event.wait(0.2):
                    proc.terminate()
                    try:
                        proc.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    raise InterruptedError("ผู้ใช้ยกเลิกงาน")
            return_code = proc.returncode
        finally:
            with LOCK:
                if JOB_PROCESSES.get(job_id) is proc:
                    JOB_PROCESSES.pop(job_id, None)
    if cancel_event.is_set():
        raise InterruptedError("ผู้ใช้ยกเลิกงาน")
    output = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    return return_code, output


def run_separation(job_id: str, source: Path, workdir: Path):
    cancel_event = CANCEL_EVENTS.setdefault(job_id, threading.Event())
    try:
        if cancel_event.is_set():
            raise InterruptedError("ผู้ใช้ยกเลิกงาน")
        # Normalize every input (including WAV) to a predictable stereo 44.1 kHz PCM source.
        # This keeps all four generated stems aligned with the iPad Live audio/memory target.
        import imageio_ffmpeg
        converted = workdir / "source_normalized.wav"
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        # Demucs' audio loader looks for the ffmpeg executable on PATH.
        # imageio-ffmpeg bundles ffmpeg.exe, so expose that directory to this
        # process tree without requiring a machine-wide FFmpeg installation.
        runtime_env = os.environ.copy()
        runtime_env["PATH"] = str(Path(ffmpeg).resolve().parent) + os.pathsep + runtime_env.get("PATH", "")
        runtime_env["IMAGEIO_FFMPEG_EXE"] = ffmpeg
        ffmpeg_check = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, env=runtime_env)
        if ffmpeg_check.returncode != 0:
            raise RuntimeError("เรียกใช้ FFmpeg จาก imageio-ffmpeg ไม่สำเร็จ: " + (ffmpeg_check.stderr or ffmpeg_check.stdout or "")[-1500:])
        conv_code, conv_log = run_cancellable_process(
            job_id,
            [ffmpeg, "-y", "-i", str(source), "-vn", "-map_metadata", "-1",
             "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(converted)],
            env=runtime_env, cwd=str(ROOT), log_path=workdir / "ffmpeg-convert.log"
        )
        if conv_code != 0 or not converted.exists() or converted.stat().st_size < 44:
            raise RuntimeError("แปลงไฟล์ต้นฉบับเป็น WAV stereo 44.1 kHz ไม่สำเร็จ: " + (conv_log or "")[-2500:])
        input_audio = converted
        if cancel_event.is_set():
            raise InterruptedError("ผู้ใช้ยกเลิกงาน")
        with LOCK: JOBS[job_id].update(state="running", progress="กำลังตรวจสอบ AI runtime และเตรียมแยกเสียง…")
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        with LOCK: JOBS[job_id].update(device=device, progress=f"กำลังแยก 4 Stem ด้วย Demucs HTDemucs ({device.upper()}) — อาจใช้เวลาหลายนาที")
        cmd = [sys.executable, "-m", "demucs", "-n", "htdemucs", "--device", device, "--out", str(workdir / "separated"), str(input_audio)]
        log_path = workdir / "demucs.log"
        return_code, log_text = run_cancellable_process(
            job_id, cmd, env=runtime_env, cwd=str(ROOT), log_path=log_path
        )
        if return_code:
            raise RuntimeError((log_text or "Demucs failed")[-5000:])
        candidates = list((workdir / "separated").glob("htdemucs/*"))
        if not candidates:
            raise RuntimeError("Demucs ไม่พบโฟลเดอร์ผลลัพธ์")
        outdir = max(candidates, key=lambda p: p.stat().st_mtime)
        stems = {}
        for key in ("vocals", "drums", "bass", "other"):
            p = outdir / f"{key}.wav"
            if not p.exists(): raise RuntimeError(f"Demucs ไม่ได้สร้างไฟล์ {key}.wav")
            stems[key] = str(p)
        infos = {k: wav_info(Path(v)) for k,v in stems.items()}
        if cancel_event.is_set():
            raise InterruptedError("ผู้ใช้ยกเลิกงาน")
        with LOCK:
            JOBS[job_id].update(state="done", progress="แยก Stem เสร็จแล้ว กรุณาฟังตรวจสอบทั้ง 4 แทร็ก", stems=stems, infos=infos, device=device, error="")
    except InterruptedError:
        shutil.rmtree(workdir, ignore_errors=True)
        with LOCK:
            JOB_PROCESSES.pop(job_id, None)
            JOBS[job_id].update(state="cancelled", progress="ยกเลิกงานแล้ว · ลบไฟล์ชั่วคราวเรียบร้อย", error="")
    except Exception as e:
        cancelled = cancel_event.is_set()
        if cancelled:
            shutil.rmtree(workdir, ignore_errors=True)
        with LOCK:
            JOB_PROCESSES.pop(job_id, None)
            if cancelled:
                JOBS[job_id].update(state="cancelled", progress="ยกเลิกงานแล้ว · ลบไฟล์ชั่วคราวเรียบร้อย", error="")
            else:
                JOBS[job_id].update(state="error", error=str(e), progress="การแยกเสียงไม่สำเร็จ")
    finally:
        with LOCK: JOB_PROCESSES.pop(job_id, None)
        CANCEL_EVENTS.pop(job_id, None)

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "index.html").read_text(encoding="utf-8")

@app.get("/metronome-engine.js")
def metronome_engine():
    return FileResponse(ROOT / "metronome-engine.js", media_type="text/javascript")

@app.get("/api/ping")
def ping():
    return {"ok": True, "service": "StageMix AI Studio", "build": APP_BUILD_ID}


@app.get("/api/health")
def health():
    try:
        import torch
        return {"ok": True, "torch": torch.__version__, "cuda": torch.cuda.is_available(),
                "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.post("/api/separate")
async def separate(file: UploadFile = File(...)):
    if not file.filename: raise HTTPException(400, "กรุณาเลือกไฟล์เพลง")
    ext = Path(file.filename).suffix.lower()
    if ext not in {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aiff", ".aif", ".mp4", ".mov", ".mkv", ".webm"}:
        raise HTTPException(400, "รองรับ WAV, MP3, FLAC, M4A, OGG, AIFF และวิดีโอ MP4, MOV, MKV, WEBM (ระบบจะดึงเฉพาะเสียง)")
    cleanup_old_jobs()
    free_bytes = shutil.disk_usage(WORK).free
    if free_bytes < MIN_FREE_DISK_BYTES:
        raise HTTPException(507, "พื้นที่ไดรฟ์เหลือน้อยกว่า 1 GB กรุณาเพิ่มพื้นที่ก่อนเริ่มแยกเสียง")
    job_id = uuid.uuid4().hex[:12]
    folder = WORK / job_id
    source = folder / ("source" + ext)
    with LOCK:
        if any(job.get("state") in {"uploading", "queued", "running", "cancelling"}
               for job in JOBS.values()):
            raise HTTPException(409, "มีงานแยกเสียงกำลังทำงานอยู่ กรุณารอให้งานปัจจุบันเสร็จก่อน")
        JOBS[job_id] = {"state":"uploading","progress":"กำลังรับไฟล์เพลง","source":str(source),"folder":str(folder),"filename":file.filename}
        CANCEL_EVENTS[job_id] = threading.Event()
    size = 0
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with source.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk: break
                size += len(chunk)
                if size > 500 * 1024 * 1024:
                    raise HTTPException(413, "ไฟล์ใหญ่เกิน 500 MB")
                out.write(chunk)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        with LOCK:
            JOBS.pop(job_id, None)
            CANCEL_EVENTS.pop(job_id, None)
        raise
    with LOCK:
        JOBS[job_id].update(state="queued", progress="เข้าคิวแล้ว")
    threading.Thread(target=run_separation, args=(job_id,source,folder), daemon=True).start()
    return {"jobId":job_id}


@app.post("/api/import-moises")
@app.post("/api/import-stems")
async def import_moises(vocals: UploadFile = File(...), drums: UploadFile = File(...),
                        bass: UploadFile = File(...), other: UploadFile = File(...)):
    """Import four aligned WAV stems from an external stem-separation service without running Demucs."""
    uploads = {"vocals": vocals, "drums": drums, "bass": bass, "other": other}
    for key, upload in uploads.items():
        if not upload.filename or Path(upload.filename).suffix.lower() != ".wav":
            raise HTTPException(400, f"ไฟล์ {key} ต้องเป็นไฟล์ WAV")
    cleanup_old_jobs()
    if shutil.disk_usage(WORK).free < MIN_FREE_DISK_BYTES:
        raise HTTPException(507, "พื้นที่ไดรฟ์เหลือน้อยกว่า 1 GB กรุณาเพิ่มพื้นที่ก่อนนำเข้า Stem")
    job_id = uuid.uuid4().hex[:12]
    folder = WORK / job_id
    with LOCK:
        if any(job.get("state") in {"uploading", "queued", "running", "cancelling"} for job in JOBS.values()):
            raise HTTPException(409, "มีงานประมวลผลกำลังทำงานอยู่ กรุณารอให้งานปัจจุบันเสร็จก่อน")
        JOBS[job_id] = {"state":"uploading", "progress":"กำลังรับไฟล์ Stem จากแหล่งภายนอก",
                        "folder":str(folder), "filename":"External stems", "source":""}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        originals = {}
        total = 0
        for key, upload in uploads.items():
            target = folder / f"external_{key}_original.wav"
            size = 0
            with target.open("wb") as out:
                while True:
                    chunk = await upload.read(1024 * 1024)
                    if not chunk: break
                    size += len(chunk)
                    total += len(chunk)
                    if size > 500 * 1024 * 1024 or total > 1500 * 1024 * 1024:
                        raise HTTPException(413, "ไฟล์ Stem ใหญ่เกินกำหนด (สูงสุด 500 MB ต่อแทร็ก / 1.5 GB รวม)")
                    out.write(chunk)
            if size < 44: raise HTTPException(400, f"ไฟล์ {key} ว่างหรือไม่ใช่ WAV ที่สมบูรณ์")
            originals[key] = target
        original_infos = validated_wav_infos(originals)
        durations = [info["duration"] for info in original_infos.values()]
        if max(durations) - min(durations) > 0.10:
            raise HTTPException(422, "ความยาว Stem ต่างกันเกิน 0.10 วินาที กรุณาส่งออกใหม่ให้ทุกแทร็กเริ่มและจบตรงกัน")
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        runtime_env = os.environ.copy()
        runtime_env["PATH"] = str(Path(ffmpeg).resolve().parent) + os.pathsep + runtime_env.get("PATH", "")
        runtime_env["IMAGEIO_FFMPEG_EXE"] = ffmpeg
        stems = {}
        for key, src in originals.items():
            target = folder / f"{key}.wav"
            proc = subprocess.run([ffmpeg, "-y", "-i", str(src), "-vn", "-map_metadata", "-1",
                                   "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(target)],
                                  capture_output=True, text=True, env=runtime_env)
            if proc.returncode or not target.exists() or target.stat().st_size < 44:
                raise HTTPException(422, f"แปลงไฟล์ {key} เป็น WAV มาตรฐานไม่สำเร็จ: " + (proc.stderr or "")[-1000:])
            stems[key] = str(target)
        infos = {key:wav_info(Path(path)) for key,path in stems.items()}
        durations = [infos[key]["duration"] for key in uploads]
        if max(durations) - min(durations) > 0.10:
            raise HTTPException(422, "หลังแปลงไฟล์แล้วความยาว Stem ไม่ตรงกันเกิน 0.10 วินาที")
        source_mix = folder / "source_normalized.wav"
        args = [ffmpeg, "-y"]
        for key in uploads: args += ["-i", stems[key]]
        args += ["-filter_complex", "[0:a][1:a][2:a][3:a]amix=inputs=4:duration=longest:normalize=0[mix]",
                 "-map", "[mix]", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(source_mix)]
        mix = subprocess.run(args, capture_output=True, text=True, env=runtime_env)
        if mix.returncode or not source_mix.exists():
            raise HTTPException(422, "สร้างไฟล์รวมสำหรับวิเคราะห์ BPM ไม่สำเร็จ: " + (mix.stderr or "")[-1200:])
        with LOCK:
            JOBS[job_id].update(state="done", progress="นำเข้า Stem สำเร็จ · 4 Stem พร้อมตรวจฟังและสร้าง Song Pack",
                                stems=stems, infos=infos, device="external", error="")
        return {"jobId":job_id, "source":"External stems"}
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        with LOCK: JOBS.pop(job_id, None)
        raise

@app.post("/api/import-pack")
async def import_pack(file: UploadFile = File(...)):
    """Safely reopen a StageMix Song Pack in PC Studio for further editing."""
    if not file.filename or Path(file.filename).suffix.lower() != ".stagemix":
        raise HTTPException(400, "กรุณาเลือกไฟล์ .stagemix")
    cleanup_old_jobs()
    if shutil.disk_usage(WORK).free < MIN_FREE_DISK_BYTES:
        raise HTTPException(507, "พื้นที่ไดรฟ์เหลือน้อยกว่า 1 GB กรุณาเพิ่มพื้นที่ก่อนเปิด Song Pack")
    job_id = uuid.uuid4().hex[:12]
    folder = WORK / job_id
    with LOCK:
        if any(job.get("state") in {"uploading", "queued", "running", "cancelling"}
               for job in JOBS.values()):
            raise HTTPException(409, "มีงานประมวลผลกำลังทำงานอยู่ กรุณารอให้งานปัจจุบันเสร็จก่อน")
        JOBS[job_id] = {"state": "uploading", "progress": "กำลังตรวจสอบ Song Pack",
                        "folder": str(folder), "filename": file.filename, "source": ""}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        pack_path = folder / "incoming.stagemix"
        total = 0
        with pack_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 1500 * 1024 * 1024:
                    raise HTTPException(413, "Song Pack ใหญ่เกินกำหนด (สูงสุด 1.5 GB)")
                if shutil.disk_usage(WORK).free < MIN_FREE_DISK_BYTES + len(chunk):
                    raise HTTPException(507, "พื้นที่ไดรฟ์ไม่พอสำหรับเปิด Pack โดยยังเหลือพื้นที่สำรอง 1 GB")
                out.write(chunk)
        expected = {"manifest.json"} | {f"stems/{key}.audio" for key in ("vocals", "drums", "bass", "other")}
        try:
            with zipfile.ZipFile(pack_path, "r") as archive:
                members = archive.infolist()
                names = [item.filename for item in members]
                if len(names) != len(set(names)) or not expected.issubset(set(names)):
                    raise HTTPException(422, "โครงสร้าง Song Pack ไม่ถูกต้อง หรือมีไฟล์ที่ไม่รองรับ")
                if any(name not in expected and not re.fullmatch(r"counting/[0-9a-f]{12}\.(wav|mp3|ogg|m4a|aac|flac)", name) for name in names):
                    raise HTTPException(422, "Song Pack มีไฟล์ Counting ที่ไม่รองรับ")
                unpacked_total = sum(item.file_size for item in members)
                if unpacked_total > 1500 * 1024 * 1024:
                    raise HTTPException(422, "ขนาดข้อมูลภายใน Song Pack ใหญ่เกินกำหนด (สูงสุด 1.5 GB)")
                if shutil.disk_usage(WORK).free < MIN_FREE_DISK_BYTES + unpacked_total:
                    raise HTTPException(507, "พื้นที่ไดรฟ์ไม่พอสำหรับแตกข้อมูล Song Pack โดยยังเหลือพื้นที่สำรอง 1 GB")
                manifest_info = archive.getinfo("manifest.json")
                if manifest_info.file_size > 2 * 1024 * 1024:
                    raise HTTPException(422, "ไฟล์ Manifest ใหญ่เกินกำหนด")
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                if not isinstance(manifest, dict) or manifest.get("format") != "StageMixAI" or manifest.get("version") != 1:
                    raise HTTPException(422, "ไม่รู้จักรูปแบบ Song Pack นี้")
                counting_in = manifest.get("countingClips", [])
                if not isinstance(counting_in, list) or len(counting_in) > 100:
                    raise HTTPException(422, "ข้อมูล Counting Track ใน Pack ไม่ถูกต้อง")
                counting_files = set()
                counting_ids = set()
                for clip in counting_in:
                    if not isinstance(clip, dict):
                        raise HTTPException(422, "ข้อมูล Counting Clip ไม่ถูกต้อง")
                    clip_id, clip_path = clip.get("id"), clip.get("path")
                    role = clip.get("role", "counting")
                    if role not in {"counting", "start"}:
                        raise HTTPException(422, "ประเภท Counting Clip ไม่ถูกต้อง")
                    if (not isinstance(clip_id, str) or not re.fullmatch(r"[0-9a-f]{12}", clip_id)
                            or clip_id in counting_ids or not isinstance(clip_path, str) or not re.fullmatch(r"counting/[0-9a-f]{12}\.(wav|mp3|ogg|m4a|aac|flac)", clip_path)
                            or clip_path not in names):
                        raise HTTPException(422, "ตำแหน่งไฟล์ Counting Clip ใน Pack ไม่ถูกต้อง")
                    try:
                        start_time = float(clip.get("startTime", 0))
                        source_start = float(clip.get("sourceStart", 0))
                        clip_duration = float(clip.get("duration", 0))
                        stretch_rate = float(clip.get("stretchRate", 1))
                    except (TypeError, ValueError, OverflowError) as exc:
                        raise HTTPException(422, "เวลา Counting Clip ไม่ถูกต้อง") from exc
                    if (not all(math.isfinite(v) for v in (start_time, source_start, clip_duration, stretch_rate))
                            or not -120 <= start_time <= 24 * 60 * 60 or source_start < 0 or clip_duration <= 0 or clip_duration > 3600
                            or not .5 <= stretch_rate <= 2.5 or not isinstance(clip.get("label", ""), str)):
                        raise HTTPException(422, "ช่วงเวลา Counting Clip อยู่นอกค่าที่รองรับ")
                    info = archive.getinfo(clip_path)
                    if info.file_size < 16 or info.file_size > 100 * 1024 * 1024:
                        raise HTTPException(422, "ขนาดไฟล์ Counting Clip ไม่ถูกต้อง")
                    counting_files.add(clip_path)
                    counting_ids.add(clip_id)
                if set(names) != expected | counting_files:
                    raise HTTPException(422, "มีไฟล์ Counting ที่ไม่ได้ระบุใน Manifest")
                try:
                    meter = int(manifest.get("meter", 4))
                    bars = int(manifest.get("bars", 2))
                    base_bpm = float(manifest.get("baseBpm", 120))
                    play_bpm = float(manifest.get("playBpm", base_bpm))
                except (TypeError, ValueError, OverflowError) as exc:
                    raise HTTPException(422, "ค่า BPM, Meter หรือ Count-in ใน Pack ไม่ถูกต้อง") from exc
                if meter not in (3, 4) or bars not in (1, 2, 4) or not (40 <= base_bpm <= 240 and 40 <= play_bpm <= 240):
                    raise HTTPException(422, "ค่า BPM, Meter หรือ Count-in ใน Pack อยู่นอกช่วงที่รองรับ")
                if manifest.get("keyMode", "") not in ("", "major", "minor"):
                    raise HTTPException(422, "รูปแบบคีย์ใน Pack ไม่ถูกต้อง")
                try:
                    transpose = int(manifest.get("transposeSemitones", 0))
                except (TypeError, ValueError, OverflowError) as exc:
                    raise HTTPException(422, "ค่า Transpose ใน Pack ไม่ถูกต้อง") from exc
                if not -12 <= transpose <= 12:
                    raise HTTPException(422, "ค่า Transpose ใน Pack อยู่นอกช่วงที่รองรับ")
                sections_in = manifest.get("sections", [])
                if not isinstance(sections_in, list) or len(sections_in) > 100 or any(not isinstance(item, dict) for item in sections_in):
                    raise HTTPException(422, "ข้อมูล Section Marker ใน Pack ไม่ถูกต้อง")
                analysis_in = manifest.get("analysis")
                if analysis_in is not None:
                    if not isinstance(analysis_in, dict):
                        raise HTTPException(422, "ข้อมูล Beat Grid ใน Pack ไม่ถูกต้อง")
                    try:
                        analysis_bpm = float(analysis_in.get("bpm"))
                        analysis_meter = int(analysis_in.get("meter"))
                        analysis_duration = float(analysis_in.get("duration"))
                        beat_values = [float(value) for value in analysis_in.get("beatTimes", [])]
                    except (TypeError, ValueError, OverflowError) as exc:
                        raise HTTPException(422, "ข้อมูล Beat Grid ใน Pack ไม่ถูกต้อง") from exc
                    if (not 40 <= analysis_bpm <= 240 or analysis_meter != meter
                            or not 0 < analysis_duration <= 24 * 60 * 60 or len(beat_values) < 8
                            or any(not 0 <= value < analysis_duration for value in beat_values)
                            or any(beat_values[index] >= beat_values[index + 1] for index in range(len(beat_values) - 1))):
                        raise HTTPException(422, "ข้อมูล BPM หรือ Beat Grid ใน Pack ไม่ถูกต้อง")
                stem_meta = manifest.get("stems")
                if not isinstance(stem_meta, dict):
                    raise HTTPException(422, "Song Pack ไม่มีข้อมูล Stem ครบถ้วน")
                stems = {}
                for key in ("vocals", "drums", "bass", "other"):
                    member_name = f"stems/{key}.audio"
                    info = archive.getinfo(member_name)
                    if info.file_size < 44 or info.file_size > 500 * 1024 * 1024:
                        raise HTTPException(422, f"ขนาดไฟล์ {key} ใน Song Pack ไม่ถูกต้อง")
                    meta = stem_meta.get(key)
                    if not isinstance(meta, dict) or meta.get("path") != member_name:
                        raise HTTPException(422, f"ข้อมูลตำแหน่งไฟล์ {key} ใน Manifest ไม่ถูกต้อง")
                    try:
                        gain = float(meta.get("gain", 1))
                    except (TypeError, ValueError, OverflowError) as exc:
                        raise HTTPException(422, f"ค่า Gain ของ {key} ใน Pack ไม่ถูกต้อง") from exc
                    if not 0 <= gain <= 1.5:
                        raise HTTPException(422, f"ค่า Gain ของ {key} ใน Pack อยู่นอกช่วงที่รองรับ")
                    target = folder / f"{key}.wav"
                    copied = 0
                    with archive.open(info, "r") as src, target.open("wb") as dst:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > 500 * 1024 * 1024:
                                raise HTTPException(422, f"ไฟล์ {key} ใหญ่เกินกำหนด")
                            dst.write(chunk)
                    if copied != info.file_size:
                        raise HTTPException(422, f"ไฟล์ {key} ใน Song Pack ไม่สมบูรณ์")
                    stems[key] = str(target)
                for clip in counting_in:
                    clip_path = clip["path"]
                    target = folder / Path(clip_path).name
                    copied = 0
                    with archive.open(clip_path, "r") as src, target.open("wb") as dst:
                        while True:
                            chunk = src.read(1024 * 1024)
                            if not chunk:
                                break
                            copied += len(chunk)
                            if copied > 100 * 1024 * 1024:
                                raise HTTPException(422, "ไฟล์ Counting Clip ใหญ่เกินกำหนด")
                            dst.write(chunk)
                    if copied != archive.getinfo(clip_path).file_size:
                        raise HTTPException(422, "ไฟล์ Counting Clip ไม่สมบูรณ์")
        except (zipfile.BadZipFile, zipfile.LargeZipFile, json.JSONDecodeError, UnicodeDecodeError,
                KeyError, RuntimeError, EOFError, OSError) as exc:
            raise HTTPException(422, "ไฟล์ Song Pack เสียหายหรืออ่านไม่ได้") from exc
        infos = validated_wav_infos({key: Path(path) for key, path in stems.items()})
        durations = [infos[key]["duration"] for key in stems]
        rates = [infos[key]["sampleRate"] for key in stems]
        song_duration = min(durations)
        sections = []
        seen_section_ids = set()
        previous_section_time = -1.0
        previous_section_beat = -1
        for index, item in enumerate(sections_in):
            try:
                section_time = float(item.get("startTime", 0))
                raw_beat, raw_bar, raw_count = item.get("startBeat", -1), item.get("startBar", 1), item.get("countInBars", 0)
                if any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(float(value)) or not float(value).is_integer()
                       for value in (raw_beat, raw_bar, raw_count)):
                    raise ValueError()
                section_beat, section_bar, count_bars = int(raw_beat), int(raw_bar), int(raw_count)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(422, "ตำแหน่ง Beat, ห้อง หรือ Count In ของ Section Marker ไม่ถูกต้อง") from exc
            section_id = item.get("id", f"section-{index + 1}")
            section_label = item.get("label", f"ท่อน {index + 1}")
            if (not isinstance(section_id, str) or not section_id.strip() or len(section_id) > 80
                    or not isinstance(section_label, str) or not section_label.strip() or len(section_label) > 80
                    or section_id in seen_section_ids or not math.isfinite(section_time)
                    or not 0 <= section_time <= song_duration or section_bar < 1
                    or count_bars not in (0, 1, 2, 4) or section_time <= previous_section_time):
                raise HTTPException(422, "ข้อมูลชื่อ, ID, เวลา หรือ Count In ของ Section Marker ไม่ถูกต้อง")
            if analysis_in is not None:
                if (section_beat < 0 or section_beat >= len(beat_values)
                        or abs(beat_values[section_beat] - section_time) > 0.12
                        or section_bar != section_beat // meter + 1
                        or section_beat <= previous_section_beat
                        or (index == 0 and count_bars > 0)
                        or (count_bars and section_beat - count_bars * meter <= previous_section_beat)):
                    raise HTTPException(422, "Section Marker ไม่ตรงกับ Beat Grid หรือ Count In ทับท่อนก่อนหน้า")
            elif (section_beat < (-1 if index == 0 else 0) or count_bars
                  or (index > 0 and section_beat <= previous_section_beat)):
                raise HTTPException(422, "Section Marker ที่มี Count In ต้องมี Beat Grid ที่ถูกต้องและเรียงตามลำดับ")
            sections.append({**item, "id": section_id, "label": section_label,
                             "startTime": section_time, "startBeat": section_beat,
                             "startBar": section_bar, "countInBars": count_bars})
            seen_section_ids.add(section_id)
            previous_section_time = section_time
            previous_section_beat = section_beat
        if max(durations) - min(durations) > 0.10:
            raise HTTPException(422, "ความยาว Stem ใน Song Pack ไม่ตรงกันเกิน 0.10 วินาที")
        if len(set(rates)) != 1:
            raise HTTPException(422, "Sample Rate ของ Stem ใน Song Pack ไม่ตรงกัน")
        try:
            song_start = float(manifest.get("songStartSeconds", 0))
        except (TypeError, ValueError, OverflowError) as exc:
            raise HTTPException(422, "ตำแหน่ง Song Start ใน Pack ไม่ถูกต้อง") from exc
        if not 0 <= song_start <= min(durations):
            raise HTTPException(422, "ตำแหน่ง Song Start ใน Pack เกินความยาว Stem")
        pack_path.unlink(missing_ok=True)
        if shutil.disk_usage(WORK).free < MIN_FREE_DISK_BYTES + max(info.file_size for info in members if info.filename.startswith("stems/")):
            raise HTTPException(507, "พื้นที่ไดรฟ์ไม่พอสำหรับสร้างไฟล์รวมจาก Stem")
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        runtime_env = os.environ.copy()
        runtime_env["PATH"] = str(Path(ffmpeg).resolve().parent) + os.pathsep + runtime_env.get("PATH", "")
        runtime_env["IMAGEIO_FFMPEG_EXE"] = ffmpeg
        source_mix = folder / "source_normalized.wav"
        args = [ffmpeg, "-y"]
        for key in ("vocals", "drums", "bass", "other"):
            args += ["-i", stems[key]]
        args += ["-filter_complex", "[0:a][1:a][2:a][3:a]amix=inputs=4:duration=longest:normalize=0[mix]",
                 "-map", "[mix]", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(source_mix)]
        mix = subprocess.run(args, capture_output=True, text=True, env=runtime_env)
        if mix.returncode or not source_mix.exists() or source_mix.stat().st_size < 44:
            raise HTTPException(422, "สร้างไฟล์รวมสำหรับวิเคราะห์เพลงจาก Pack ไม่สำเร็จ")
        manifest["sections"] = sections
        with LOCK:
            JOBS[job_id].update(state="done", progress="เปิด Song Pack สำเร็จ · พร้อมแก้ไขและส่งออกใหม่",
                                source=str(source_mix), stems=stems, infos=infos, device="pack",
                                analysis=manifest.get("analysis"), countingClips=counting_in, error="")
        return {"jobId": job_id, "manifest": manifest}
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        with LOCK:
            JOBS.pop(job_id, None)
        raise


@app.post("/api/jobs/{job_id}/counting-clip")
async def upload_counting_clip(job_id: str, file: UploadFile = File(...)):
    with LOCK:
        job = JOBS.get(job_id)
    if not job or job.get("state") != "done":
        raise HTTPException(404, "ไม่พบงานเพลงที่พร้อมใช้งาน")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".wav", ".mp3", ".ogg", ".m4a", ".aac", ".flac"}:
        raise HTTPException(400, "รองรับ Counting Audio: WAV, MP3, OGG, M4A, AAC, FLAC")
    clip_id = uuid.uuid4().hex[:12]
    target = Path(job["folder"]) / f"{clip_id}{suffix}"
    total = 0
    try:
        with target.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 100 * 1024 * 1024:
                    raise HTTPException(413, "Counting Clip ใหญ่เกิน 100 MB")
                out.write(chunk)
        if total < 16:
            raise HTTPException(422, "ไฟล์ Counting Clip ว่างหรือไม่สมบูรณ์")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return {"id": clip_id, "name": Path(file.filename or "Counting Audio").name[:120],
            "path": f"counting/{clip_id}{suffix}", "url": f"/api/jobs/{job_id}/counting/{clip_id}", "size": total}

@app.post("/api/jobs/{job_id}/counting-tts")
async def create_counting_tts(job_id: str, request: Request):
    """Generate a Thai neural speech clip through Microsoft Edge TTS and store it in the Song Pack workspace."""
    with LOCK:
        job = JOBS.get(job_id)
    if not job or job.get("state") != "done":
        raise HTTPException(404, "ไม่พบงานเพลงที่พร้อมใช้งาน")
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "ข้อมูลข้อความไม่ถูกต้อง")
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "กรุณาพิมพ์ข้อความที่ต้องการให้พูด")
    if len(text) > 240:
        raise HTTPException(400, "ข้อความยาวเกิน 240 ตัวอักษร")
    voice = str(payload.get("voice") or "th-TH-PremwadeeNeural")
    if voice not in {"th-TH-PremwadeeNeural", "th-TH-NiwatNeural", "en-US-GuyNeural", "en-US-JennyNeural"}:
        raise HTTPException(400, "ไม่รองรับเสียงที่เลือก")
    try:
        import edge_tts
        clip_id = uuid.uuid4().hex[:12]
        target = Path(job["folder"]) / f"{clip_id}.mp3"
        communicate = edge_tts.Communicate(text, voice, rate="+0%", volume="+0%", pitch="+0Hz")
        await communicate.save(str(target))
        if not target.exists() or target.stat().st_size < 128:
            raise RuntimeError("TTS ไม่ได้สร้างไฟล์เสียง")
    except HTTPException:
        raise
    except Exception as exc:
        target = locals().get("target")
        if target:
            target.unlink(missing_ok=True)
        raise HTTPException(502, "สร้างเสียงพูดไม่สำเร็จ ตรวจสอบอินเทอร์เน็ตแล้วลองใหม่: " + str(exc)[:220])
    return {"id": clip_id, "name": text[:120], "path": f"counting/{clip_id}.mp3",
            "url": f"/api/jobs/{job_id}/counting/{clip_id}", "size": target.stat().st_size,
            "voice": voice}

@app.get("/api/jobs/{job_id}/counting/{clip_id}")
def get_counting_clip(job_id: str, clip_id: str):
    with LOCK:
        job = JOBS.get(job_id)
    if not job or job.get("state") != "done" or not re.fullmatch(r"[0-9a-f]{12}", clip_id):
        raise HTTPException(404, "ไม่พบ Counting Clip")
    matches = list(Path(job["folder"]).glob(clip_id + ".*"))
    if len(matches) != 1 or matches[0].suffix.lower() not in {".wav", ".mp3", ".ogg", ".m4a", ".aac", ".flac"}:
        raise HTTPException(404, "ไม่พบไฟล์ Counting Clip")
    return FileResponse(matches[0])

@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    with LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(404, "ไม่พบงาน")
        if job.get("state") not in {"queued", "running"}:
            raise HTTPException(409, "งานนี้ไม่อยู่ในสถานะที่ยกเลิกได้")
        event = CANCEL_EVENTS.get(job_id)
        if event is None:
            raise HTTPException(409, "ไม่พบตัวควบคุมงาน กรุณารีเฟรชสถานะ")
        event.set()
        job.update(state="cancelling", progress="กำลังยกเลิกและหยุดการประมวลผล…")
    return {"jobId": job_id, "state": "cancelling"}

@app.post("/api/jobs/{job_id}/analyze")
def analyze_job(job_id: str, data: dict):
    with LOCK: j = JOBS.get(job_id)
    if not j or j.get("state") != "done": raise HTTPException(400, "กรุณาแยกเสียงให้เสร็จก่อน")
    try:
        meter = int(data.get("meter", 4))
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(400, "Meter ไม่ถูกต้อง กรุณาเลือก 3/4 หรือ 4/4")
    if meter not in (3, 4): raise HTTPException(400, "รองรับเฉพาะ 3/4 และ 4/4")
    source = Path(j["folder"]) / "source_normalized.wav"
    if not source.exists(): raise HTTPException(404, "ไม่พบไฟล์ต้นฉบับที่เตรียมไว้")
    try:
        available_stems = j.get("stems", {})
        rhythm_paths = {
            name: str(Path(path))
            for name, path in available_stems.items()
            if name in {"drums", "bass", "other", "vocals"} and Path(path).is_file()
        }
        # Stem files improve rhythm evidence when present, but are optional.
        result = analyze_song(str(source), meter, rhythm_paths=rhythm_paths)
        with LOCK: JOBS[job_id]["analysis"] = result
        return result
    except Exception as e:
        raise HTTPException(422, "วิเคราะห์เพลงไม่สำเร็จ: " + str(e))

@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    with LOCK: j = JOBS.get(job_id)
    if not j: raise HTTPException(404,"ไม่พบงาน")
    return {k:v for k,v in j.items() if k not in {"source","folder","stems"}}

@app.get("/api/jobs/{job_id}/stem/{stem}")
def get_stem(job_id: str, stem: str):
    with LOCK: j = JOBS.get(job_id)
    if not j or j.get("state") != "done" or stem not in j.get("stems",{}): raise HTTPException(404,"ไม่พบ Stem")
    return FileResponse(j["stems"][stem], media_type="audio/wav", filename=f"{stem}.wav")

@app.get("/api/jobs/{job_id}/stems-wav.zip")
def download_stems_wav(job_id: str):
    """Export the four already-prepared stems as a GarageBand-friendly WAV ZIP."""
    with LOCK:
        j = JOBS.get(job_id)
    if not j or j.get("state") != "done":
        raise HTTPException(404, "ไม่พบ Stem ที่พร้อมส่งออก")
    stems = j.get("stems", {})
    ordered = (("vocals", "01-Vocals.wav"), ("drums", "02-Drums.wav"),
               ("bass", "03-Bass.wav"), ("other", "04-Other.wav"))
    paths = []
    for key, filename in ordered:
        raw_path = stems.get(key)
        path = Path(raw_path) if raw_path else None
        if path is None or not path.is_file():
            raise HTTPException(404, f"ไม่พบไฟล์ Stem: {key}")
        try:
            wav_info(path)
        except Exception as exc:
            raise HTTPException(422, f"ไฟล์ Stem {key} ไม่ใช่ WAV ที่สมบูรณ์") from exc
        paths.append((path, filename))
    out = Path(j["folder"]) / "garageband-stems.zip"
    try:
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, filename in paths:
                archive.write(path, arcname=filename)
    except (OSError, zipfile.BadZipFile) as exc:
        raise HTTPException(500, "สร้างไฟล์ WAV สำหรับ GarageBand ไม่สำเร็จ") from exc
    return FileResponse(out, media_type="application/zip", filename="StageMix-GarageBand-Stems.zip")


@app.get("/api/jobs/{job_id}/waveform/{stem}")
def get_waveform(job_id: str, stem: str):
    with LOCK: j = JOBS.get(job_id)
    if not j or j.get("state") != "done" or stem not in j.get("stems", {}):
        raise HTTPException(404, "ไม่พบ Stem")
    try:
        peaks = []
        with wave.open(str(j["stems"][stem]), "rb") as audio:
            width = audio.getsampwidth()
            frames = audio.getnframes()
            rate = audio.getframerate()
            if width != 2:
                raise ValueError("รองรับ waveform จาก PCM 16-bit WAV เท่านั้น")
            bins = 1200
            chunk = max(1, (frames + bins - 1) // bins)
            while True:
                raw = audio.readframes(chunk)
                if not raw:
                    break
                peak = max((abs(sample[0]) for sample in struct.iter_unpack("<h", raw)), default=0)
                peaks.append(round(float(peak) / 32768.0, 4))
        return {"stem": stem, "duration": frames / max(1, rate), "peaks": peaks}
    except Exception as exc:
        raise HTTPException(422, "สร้าง Waveform ไม่สำเร็จ: " + str(exc))

@app.post("/api/jobs/{job_id}/export")
def export_pack(job_id: str, data: dict):
    with LOCK: j = JOBS.get(job_id)
    if not j or j.get("state") != "done": raise HTTPException(400,"งานแยกเสียงยังไม่เสร็จ")
    title = safe_name(str(data.get("title") or "เพลงใหม่"))
    def number(k, default, lo, hi):
        try: v=float(data.get(k,default))
        except: raise HTTPException(400,f"{k} ไม่ถูกต้อง")
        if not lo <= v <= hi: raise HTTPException(400,f"{k} ต้องอยู่ระหว่าง {lo}–{hi}")
        return v
    base = number("baseBpm",120,40,240); play = number("playBpm",base,40,240)
    try:
        meter = int(data.get("meter",4)); bars = int(data.get("bars",2))
    except (TypeError, ValueError):
        raise HTTPException(400,"Meter หรือ Count-in ไม่ถูกต้อง")
    if meter not in (3,4) or bars not in (1,2,4): raise HTTPException(400,"Meter หรือ Count-in ไม่รองรับ")
    gains = data.get("gains",{})
    if not isinstance(gains, dict): raise HTTPException(400,"ข้อมูล Gain ไม่ถูกต้อง")
    analysis = data.get("analysis") if isinstance(data.get("analysis"), dict) else None
    if analysis:
        beats = analysis.get("beatTimes")
        try:
            if not isinstance(beats, list) or len(beats) < 8:
                raise ValueError()
            analysis_bpm = float(analysis.get("bpm"))
            analysis_meter = int(analysis.get("meter"))
            beat_values = [float(value) for value in beats]
            if not 40 <= analysis_bpm <= 240 or analysis_meter not in (3, 4) or analysis_meter != meter:
                raise ValueError()
            if any(not (0 <= value < float(analysis.get("duration", 0))) for value in beat_values):
                raise ValueError()
            if any(beat_values[i] >= beat_values[i + 1] for i in range(len(beat_values) - 1)):
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise HTTPException(400, "ข้อมูล BPM / Meter / Beat Grid ไม่ถูกต้อง หรือไม่ตรงกับ Time Signature ที่เลือก")
        analysis = {**analysis, "beatTimes": beat_values}
    sections_in = data.get("sections", [])
    if not isinstance(sections_in, list) or len(sections_in) > 100:
        raise HTTPException(400, "ข้อมูล Section Marker ไม่ถูกต้อง")
    sections = []
    seen_ids = set()
    for i, item in enumerate(sections_in):
        if not isinstance(item, dict):
            raise HTTPException(400, "Section Marker ต้องเป็น object")
        try:
            start_time = float(item.get("startTime", 0))
            start_beat = int(item.get("startBeat", -1))
            count_bars = int(item.get("countInBars", 0))
        except (TypeError, ValueError):
            raise HTTPException(400, "ตำแหน่งหรือ Count In ของ Marker ไม่ถูกต้อง")
        label = str(item.get("label") or f"ท่อน {i+1}").strip()[:80]
        marker_id = str(item.get("id") or f"section-{i+1}")[:80]
        if marker_id in seen_ids or not label or start_time < 0 or start_time > max(j["infos"][k]["duration"] for k in ("vocals","drums","bass","other")) or count_bars not in (0,1,2,4):
            raise HTTPException(400, "ชื่อ, เวลา, ID หรือจำนวนห้อง Count In ของ Marker ไม่ถูกต้อง")
        if i == 0 and count_bars:
            raise HTTPException(400, "Count In ก่อนเริ่มเพลงให้ตั้งจากค่า Count-in หลัก ไม่ใช่ Section Marker")
        if analysis and (start_beat < 0 or start_beat >= len(analysis["beatTimes"])):
            raise HTTPException(400, "Marker ทุกจุดต้องผูกกับ Beat Grid ที่วิเคราะห์ได้")
        if not analysis and i > 0 and start_beat < 0:
            raise HTTPException(400, "Marker หลังจากจุดแรกต้องผูกกับ Beat Grid ที่วิเคราะห์ได้")
        if count_bars and not analysis:
            raise HTTPException(400, "ต้องวิเคราะห์ Beat Grid ก่อนตั้ง Count In ระหว่างท่อน")
        if sections and (start_time <= sections[-1]["startTime"] or start_beat <= sections[-1]["startBeat"]):
            raise HTTPException(400, "Marker ต้องเรียงตามเวลาและ Beat จากน้อยไปมาก")
        if analysis and sections and count_bars:
            previous_beat = int(sections[-1]["startBeat"])
            if start_beat - count_bars * int(analysis.get("meter", meter)) <= previous_beat:
                raise HTTPException(400, f"Count In ของ Marker {label} ทับช่วงก่อนหน้า กรุณาลดจำนวนห้อง")
        seen_ids.add(marker_id)
        sections.append({
            "id": marker_id, "label": label, "startTime": round(start_time, 4),
            "startBeat": start_beat, "startBar": int(item.get("startBar", 1)),
            "countInBars": count_bars,
        })
    if analysis:
        beats = analysis["beatTimes"]
        for marker in sections:
            expected = beats[marker["startBeat"]]
            if abs(expected - marker["startTime"]) > 0.12:
                raise HTTPException(400, "เวลา Marker ไม่ตรงกับ Beat Grid กรุณากดปรับตำแหน่งอีกครั้ง")
            if marker["startBar"] != marker["startBeat"] // meter + 1:
                raise HTTPException(400, "เลขห้องของ Marker ไม่ตรงกับ Beat Grid กรุณาปรับ Marker ใหม่")
    base_key = str(data.get("key") or "")[:20]
    key_mode = str(data.get("keyMode") or "")[:8]
    try:
        transpose_semitones = int(data.get("transposeSemitones", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "ค่าเปลี่ยนคีย์ไม่ถูกต้อง")
    if transpose_semitones < -12 or transpose_semitones > 12:
        raise HTTPException(400, "เปลี่ยนคีย์ได้ตั้งแต่ -12 ถึง +12 ครึ่งเสียง")
    if key_mode not in ("", "major", "minor"):
        raise HTTPException(400, "รูปแบบคีย์ไม่ถูกต้อง")
    song_start_seconds = number("songStartSeconds", 0, 0, min(float(j["infos"][k]["duration"]) for k in ("vocals","drums","bass","other")))
    start_voice_vol = number("startVoiceVol", .8, 0, 1)
    counting_in = data.get("countingClips", [])
    if not isinstance(counting_in, list) or len(counting_in) > 100:
        raise HTTPException(400, "ข้อมูล Counting Track ไม่ถูกต้อง")
    counting_clips = []
    counting_total = 0
    seen_counting = set()
    for clip in counting_in:
        if not isinstance(clip, dict):
            raise HTTPException(400, "ข้อมูล Counting Clip ไม่ถูกต้อง")
        clip_id, filename = clip.get("id"), clip.get("filename")
        role = clip.get("role", "counting")
        if role not in {"counting", "start"}:
            raise HTTPException(400, "ประเภท Counting Clip ไม่ถูกต้อง")
        if (not isinstance(clip_id, str) or not re.fullmatch(r"[0-9a-f]{12}", clip_id)
                or clip_id in seen_counting or not isinstance(filename, str)
                or not re.fullmatch(r"[0-9a-f]{12}\.(wav|mp3|ogg|m4a|aac|flac)", filename)):
            raise HTTPException(400, "ID หรือไฟล์ Counting Clip ไม่ถูกต้อง")
        try:
            clip_start = float(clip.get("startTime", 0)); source_start = float(clip.get("sourceStart", 0)); clip_duration = float(clip.get("duration", 0)); stretch_rate = float(clip.get("stretchRate", 1))
        except (TypeError, ValueError, OverflowError) as exc:
            raise HTTPException(400, "เวลา Counting Clip ไม่ถูกต้อง") from exc
        if (not all(math.isfinite(v) for v in (clip_start, source_start, clip_duration, stretch_rate))
                or not -120 <= clip_start <= 24 * 60 * 60 or source_start < 0 or not 0 < clip_duration <= 3600 or not .5 <= stretch_rate <= 2.5):
            raise HTTPException(400, "ช่วงเวลา Counting Clip ไม่ถูกต้อง")
        source_file = Path(j["folder"]) / filename
        if not source_file.is_file() or source_file.stat().st_size < 16 or source_file.stat().st_size > 100 * 1024 * 1024:
            raise HTTPException(400, "ไม่พบไฟล์เสียง Counting Clip หรือขนาดไม่ถูกต้อง")
        counting_total += source_file.stat().st_size
        if counting_total > 500 * 1024 * 1024:
            raise HTTPException(400, "ไฟล์ Counting รวมกันเกิน 500 MB")
        arc = f"counting/{filename}"
        counting_clips.append({"id": clip_id, "name": str(clip.get("name") or "Counting Audio")[:120], "label": str(clip.get("label") or "")[:40], "path": arc,
                               "startTime": round(clip_start, 4), "sourceStart": round(source_start, 4), "duration": round(clip_duration, 4), "stretchRate": round(stretch_rate, 5), "preRoll": bool(clip.get("preRoll", False)), "tts": bool(clip.get("tts", False)), "voice": str(clip.get("voice") or "")[:64], "role": role, "groupId": (str(clip.get("groupId"))[:64] if clip.get("groupId") else None)})
        seen_counting.add(clip_id)
    manifest = {"format":"StageMixAI","version":1,"title":title,"artist":str(data.get("artist") or "")[:160],"baseBpm":base,"playBpm":play,
        "key":base_key,"keyMode":key_mode,"transposeSemitones":transpose_semitones,
        "bars":bars,"meter":meter,"songStartSeconds":song_start_seconds,"startVoiceOn":bool(data.get("startVoiceOn",True)),"startVoiceVol":start_voice_vol,"clickOn":bool(data.get("clickOn",True)),"countOn":bool(data.get("countOn",True)),"sectionCountOn":bool(data.get("sectionCountOn",True)),
        "clickVol":number("clickVol",.65,0,1),"countVol":number("countVol",.65,0,1),
        "analysis": analysis, "sections": sections, "stems":{}, "countingClips": counting_clips}
    # Reject misaligned output instead of silently packaging stems that cannot play in sync.
    durations = [float(j["infos"][k]["duration"]) for k in ("vocals","drums","bass","other")]
    rates = [int(j["infos"][k]["sampleRate"]) for k in ("vocals","drums","bass","other")]
    if max(durations) - min(durations) > 0.10:
        raise HTTPException(422,"ความยาว Stem ต่างกันเกิน 0.10 วินาที กรุณาตรวจผล AI ก่อนส่งออก")
    if len(set(rates)) != 1:
        raise HTTPException(422,"Stem มี Sample Rate ไม่ตรงกัน ไม่สามารถสร้าง Pack ที่ซิงก์ได้")
    out = Path(j["folder"]) / (title + ".stagemix")
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
        for key in ("vocals","drums","bass","other"):
            src=Path(j["stems"][key]); info=j["infos"][key]
            try: gain=float(gains.get(key,1))
            except: gain=1
            if not 0 <= gain <= 1.5: raise HTTPException(400,f"Gain {key} ไม่ถูกต้อง")
            arc=f"stems/{key}.audio"
            z.write(src,arc)
            manifest["stems"][key]={"path":arc,"filename":f"{key}.wav","gain":gain,**info}
        written_counting_files = set()
        for clip in counting_clips:
            if clip["path"] not in written_counting_files:
                z.write(Path(j["folder"]) / Path(clip["path"]).name, clip["path"])
                written_counting_files.add(clip["path"])
        z.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,separators=(",",":")))
    return FileResponse(out, media_type="application/zip", filename=title+".stagemix")