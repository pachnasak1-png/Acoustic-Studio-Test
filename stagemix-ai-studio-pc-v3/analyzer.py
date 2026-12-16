from __future__ import annotations
from pathlib import Path

LABELS = ["Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Solo", "Outro"]

def analyze_song(path: str, meter: int = 4) -> dict:
    """Estimate beat grid and structural change points on the PC.

    Section names are deliberately suggestions: signal analysis cannot reliably
    infer musical roles (verse/chorus/solo) for every mixed recording.
    """
    import librosa
    import numpy as np

    y, sr = librosa.load(path, sr=22050, mono=True)
    if y.size < sr * 8:
        raise ValueError("เพลงสั้นเกินไปสำหรับวิเคราะห์โครงสร้าง (ต้องยาวอย่างน้อย 8 วินาที)")
    duration = float(y.size / sr)
    hop = 512
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo_arr, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset, sr=sr, hop_length=hop, units="frames", trim=False
    )
    tempo_values = np.asarray(tempo_arr).reshape(-1)
    bpm = float(tempo_values[0]) if tempo_values.size else 0.0
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop)
    beat_times = beat_times[(beat_times >= 0) & (beat_times < duration)]
    if not 40 <= bpm <= 240 or len(beat_times) < 8:
        raise ValueError("AI หา BPM/Beat ที่น่าเชื่อถือไม่พบ กรุณาตรวจเพลงหรือกำหนด BPM เอง")

    # Chroma novelty finds likely arrangement changes. Keep at least 4 bars
    # between suggested markers to avoid flooding the editor with false cues.
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop)
    norm = chroma / (np.linalg.norm(chroma, axis=0, keepdims=True) + 1e-8)
    novelty = np.zeros(norm.shape[1], dtype=np.float32)
    if norm.shape[1] > 2:
        novelty[1:] = np.mean(np.abs(np.diff(norm, axis=1)), axis=0)
    if novelty.size >= 5:
        kernel = np.ones(5, dtype=np.float32) / 5.0
        novelty = np.convolve(novelty, kernel, mode="same")
    beat_sec = 60.0 / bpm
    bar_sec = beat_sec * meter
    min_gap = max(1, int(bar_sec * 4 * sr / hop))
    peaks = librosa.util.peak_pick(
        novelty, pre_max= min_gap, post_max=min_gap,
        pre_avg=max(1, min_gap // 2), post_avg=max(1, min_gap // 2),
        delta=float(np.std(novelty) * 0.35), wait=min_gap
    )
    frame_times = librosa.frames_to_time(np.arange(novelty.size), sr=sr, hop_length=hop)
    candidates = [float(frame_times[p]) for p in peaks if 2 * bar_sec < frame_times[p] < duration - 2 * bar_sec]

    # Snap changes to the nearest beat, then enforce a minimum four-bar gap.
    snapped = []
    for t in candidates:
        nearest = int(np.argmin(np.abs(beat_times - t)))
        # Treat structural boundaries as bar starts, not arbitrary beats.
        # The phase of beat 1 is still an estimate and must be reviewed.
        bar_beat = int(round(nearest / meter) * meter)
        if bar_beat >= len(beat_times):
            continue
        bt = float(beat_times[bar_beat])
        if bt <= 0 or bt >= duration:
            continue
        if not snapped or bt - snapped[-1] >= bar_sec * 4:
            snapped.append(bt)
    boundaries = [0.0] + snapped + [duration]
    sections = []
    for i, start in enumerate(boundaries[:-1]):
        end = boundaries[i + 1]
        beat_idx = int(np.argmin(np.abs(beat_times - start)))
        beat_idx = int(round(beat_idx / meter) * meter)
        beat_idx = min(beat_idx, len(beat_times) - 1)
        start = float(beat_times[beat_idx]) if start > 0 else 0.0
        sections.append({
            "id": f"sec-{i+1}", "label": f"ท่อน {i+1}",
            "startTime": round(float(start), 3), "endTime": round(float(end), 3),
            "startBeat": beat_idx, "startBar": int(beat_idx // meter) + 1,
            "confidence": round(float(np.clip(np.mean(novelty[max(0, int(start*sr/hop)):max(1, int(end*sr/hop))]) / (np.mean(novelty)+1e-8), 0, 1)), 2)
        })
    beat_diffs = np.diff(beat_times)
    stable = float(np.clip(1.0 - (np.std(beat_diffs) / (np.mean(beat_diffs)+1e-8)), 0, 1)) if len(beat_diffs) else 0.0
    return {
        "version": 1, "duration": round(duration, 3), "bpm": round(bpm, 2),
        "meter": int(meter), "beatTimes": [round(float(t), 4) for t in beat_times],
        "firstBeatTime": round(float(beat_times[0]), 4),
        "downbeatOffset": round(float(beat_times[0]), 4),
        "tempoConfidence": round(stable, 2), "sections": sections,
        "note": "AI เป็นจุดเริ่มต้นของการวิเคราะห์ กรุณาตรวจ Beat 1 และชื่อ/ตำแหน่งท่อนก่อนส่งออก"
    }
