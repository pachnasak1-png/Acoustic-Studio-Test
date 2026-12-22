from __future__ import annotations
import json, os, re, shutil, struct, subprocess, sys, tempfile, threading, time, uuid, wave, zipfile
from pathlib import Path
from typing import Any
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from analyzer import analyze_song

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "workspace"
WORK.mkdir(exist_ok=True)
JOBS: dict[str, dict[str, Any]] = {}
LOCK = threading.Lock()
JOB_RETENTION_SECONDS = 24 * 60 * 60
MIN_FREE_DISK_BYTES = 1024 * 1024 * 1024
app = FastAPI(title="StageMix AI Studio PC")
app.mount("/assets", StaticFiles(directory=str(ROOT / "assets")), name="assets") if (ROOT / "assets").exists() else None
app.mount("/vendor", StaticFiles(directory=str(ROOT / "vendor")), name="vendor") if (ROOT / "vendor").exists() else None

def cleanup_old_jobs():
    """Remove expired job folders; never touch a job still active in this process."""
    cutoff = time.time() - JOB_RETENTION_SECONDS
    with LOCK:
        active_ids = {job_id for job_id, job in JOBS.items()
                      if job.get("state") in {"uploading", "queued", "running"}}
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

def run_separation(job_id: str, source: Path, workdir: Path):
    try:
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
        conv = subprocess.run(
            [ffmpeg, "-y", "-i", str(source), "-vn", "-map_metadata", "-1",
             "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(converted)],
            capture_output=True, text=True, env=runtime_env
        )
        if conv.returncode != 0 or not converted.exists() or converted.stat().st_size < 44:
            raise RuntimeError("แปลงไฟล์ต้นฉบับเป็น WAV stereo 44.1 kHz ไม่สำเร็จ: " + (conv.stderr or conv.stdout or "")[-2500:])
        input_audio = converted
        with LOCK: JOBS[job_id].update(state="running", progress="กำลังตรวจสอบ AI runtime และเตรียมแยกเสียง…")
        import torch
        device = "cuda" if torch.cuda.is_available() else "cpu"
        with LOCK: JOBS[job_id].update(device=device, progress=f"กำลังแยก 4 Stem ด้วย Demucs HTDemucs ({device.upper()}) — อาจใช้เวลาหลายนาที")
        cmd = [sys.executable, "-m", "demucs", "-n", "htdemucs", "--device", device, "--out", str(workdir / "separated"), str(input_audio)]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), env=runtime_env)
        if proc.returncode:
            raise RuntimeError((proc.stderr or proc.stdout or "Demucs failed")[-5000:])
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
        with LOCK:
            JOBS[job_id].update(state="done", progress="แยก Stem เสร็จแล้ว กรุณาฟังตรวจสอบทั้ง 4 แทร็ก", stems=stems, infos=infos, device=device, error="")
    except Exception as e:
        with LOCK: JOBS[job_id].update(state="error", error=str(e), progress="การแยกเสียงไม่สำเร็จ")

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "index.html").read_text(encoding="utf-8")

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
        if any(job.get("state") in {"uploading", "queued", "running"}
               for job in JOBS.values()):
            raise HTTPException(409, "มีงานแยกเสียงกำลังทำงานอยู่ กรุณารอให้งานปัจจุบันเสร็จก่อน")
        JOBS[job_id] = {"state":"uploading","progress":"กำลังรับไฟล์เพลง","source":str(source),"folder":str(folder),"filename":file.filename}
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
        with LOCK: JOBS.pop(job_id, None)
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
        if any(job.get("state") in {"uploading", "queued", "running"} for job in JOBS.values()):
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
        original_infos = {key:wav_info(path) for key,path in originals.items()}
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

@app.post("/api/jobs/{job_id}/analyze")
def analyze_job(job_id: str, data: dict):
    with LOCK: j = JOBS.get(job_id)
    if not j or j.get("state") != "done": raise HTTPException(400, "กรุณาแยกเสียงให้เสร็จก่อน")
    meter = int(data.get("meter", 4))
    if meter not in (3, 4): raise HTTPException(400, "รองรับเฉพาะ 3/4 และ 4/4")
    source = Path(j["folder"]) / "source_normalized.wav"
    if not source.exists(): raise HTTPException(404, "ไม่พบไฟล์ต้นฉบับที่เตรียมไว้")
    try:
        result = analyze_song(str(source), meter)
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
    manifest = {"format":"StageMixAI","version":1,"title":title,"artist":str(data.get("artist") or "")[:160],"baseBpm":base,"playBpm":play,
        "key":base_key,"keyMode":key_mode,"transposeSemitones":transpose_semitones,
        "bars":bars,"meter":meter,"songStartSeconds":song_start_seconds,"startVoiceOn":bool(data.get("startVoiceOn",True)),"startVoiceVol":start_voice_vol,"clickOn":bool(data.get("clickOn",True)),"countOn":bool(data.get("countOn",True)),"sectionCountOn":bool(data.get("sectionCountOn",True)),
        "clickVol":number("clickVol",.65,0,1),"countVol":number("countVol",.65,0,1),
        "analysis": analysis, "sections": sections, "stems":{}}
    # Reject misaligned output instead of silently packaging stems that cannot play in sync.
    durations = [float(j["infos"][k]["duration"]) for k in ("vocals","drums","bass","other")]
    rates = [int(j["infos"][k]["sampleRate"]) for k in ("vocals","drums","bass","other")]
    if max(durations) - min(durations) > 0.10:
        raise HTTPException(422,"ความยาว Stem ต่างกันเกิน 0.10 วินาที กรุณาตรวจผล AI ก่อนส่งออก")
    if len(set(rates)) != 1:
        raise HTTPException(422,"Stem มี Sample Rate ไม่ตรงกัน ไม่สามารถสร้าง Pack ที่ซิงก์ได้")
    out = Path(j["folder"]) / (title + ".stagemix")
    start_cue_path = None
    if manifest["startVoiceOn"]:
        try:
            import pyttsx3
            with tempfile.NamedTemporaryFile(prefix="stagemix-start-", suffix=".wav", delete=False) as cue_file:
                start_cue_path = Path(cue_file.name)
            engine = pyttsx3.init(driverName="sapi5")
            engine.setProperty("rate", 165)
            engine.setProperty("volume", start_voice_vol)
            engine.save_to_file("Start", str(start_cue_path))
            engine.runAndWait()
            engine.stop()
            with wave.open(str(start_cue_path), "rb") as cue_wav:
                if cue_wav.getnframes() <= 0 or cue_wav.getnchannels() not in (1, 2) or cue_wav.getframerate() < 8000:
                    raise ValueError("Windows TTS produced an unsupported WAV")
            manifest["startVoicePath"] = "guide/start.wav"
        except Exception as exc:
            if start_cue_path:
                start_cue_path.unlink(missing_ok=True)
            raise HTTPException(500, "สร้างเสียง START สำหรับส่งออกช่อง R ไม่สำเร็จ: " + str(exc))
    else:
        manifest["startVoicePath"] = ""
    try:
        with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
            for key in ("vocals","drums","bass","other"):
                src=Path(j["stems"][key]); info=j["infos"][key]
                try: gain=float(gains.get(key,1))
                except: gain=1
                if not 0 <= gain <= 1.5: raise HTTPException(400,f"Gain {key} ไม่ถูกต้อง")
                arc=f"stems/{key}.audio"
                z.write(src,arc)
                manifest["stems"][key]={"path":arc,"filename":f"{key}.wav","gain":gain,**info}
            if start_cue_path:
                z.write(start_cue_path, "guide/start.wav")
            z.writestr("manifest.json",json.dumps(manifest,ensure_ascii=False,separators=(",",":")))
    finally:
        if start_cue_path:
            start_cue_path.unlink(missing_ok=True)
    return FileResponse(out, media_type="application/zip", filename=title+".stagemix")
