from __future__ import annotations

def analyze_song(path: str, meter: int = 4) -> dict:
    """Estimate BPM, beat grid and likely section boundaries.

    Section boundaries and labels are suggestions. They must be reviewed in
    the PC editor before export, especially for pickups and changing meters.
    """
    import librosa
    import numpy as np

    if meter not in (3, 4):
        raise ValueError("รองรับเฉพาะ 3/4 และ 4/4")

    y, sr = librosa.load(path, sr=22050, mono=True)
    if y.size < sr * 8:
        raise ValueError("เพลงสั้นเกินไปสำหรับวิเคราะห์โครงสร้าง (ต้องยาวอย่างน้อย 8 วินาที)")
    duration = float(y.size / sr)
    hop = 512

    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    tempo_arr, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset, sr=sr, hop_length=hop,
        units="frames", trim=False
    )
    tempo_values = np.asarray(tempo_arr).reshape(-1)
    librosa_tempo = float(tempo_values[0]) if tempo_values.size else 0.0
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop)
    beat_times = beat_times[(beat_times >= 0) & (beat_times < duration)]
    if len(beat_times) < 8:
        raise ValueError("AI หา BPM/Beat ที่น่าเชื่อถือไม่พบ กรุณาตรวจเพลงหรือกำหนด BPM เอง")

    # The global librosa tempo estimate can disagree with the beat tracker
    # (especially at half/double time). The exported BPM must describe the
    # actual beat grid that the player and count-in will follow, so derive it
    # from the robust median spacing between consecutive detected beats.
    beat_intervals = np.diff(beat_times)
    valid_intervals = beat_intervals[
        np.isfinite(beat_intervals)
        & (beat_intervals >= 60.0 / 240.0)
        & (beat_intervals <= 60.0 / 40.0)
    ]
    if len(valid_intervals) < 7:
        raise ValueError("AI พบ Beat ไม่เพียงพอสำหรับคำนวณ BPM กรุณากำหนด BPM เอง")
    median_interval = float(np.median(valid_intervals))
    bpm = 60.0 / median_interval
    if not 40 <= bpm <= 240:
        raise ValueError("AI ประเมิน BPM อยู่นอกช่วง 40–240 กรุณากำหนด BPM เอง")

    # Chroma novelty suggests possible arrangement changes, not semantic labels.
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop)
    norm = chroma / (np.linalg.norm(chroma, axis=0, keepdims=True) + 1e-8)
    novelty = np.zeros(norm.shape[1], dtype=np.float32)
    if norm.shape[1] > 2:
        novelty[1:] = np.mean(np.abs(np.diff(norm, axis=1)), axis=0)
    if novelty.size >= 5:
        novelty = np.convolve(novelty, np.ones(5, dtype=np.float32) / 5.0, mode="same")

    bar_sec = (60.0 / bpm) * meter
    min_gap_frames = max(1, int(bar_sec * 4 * sr / hop))
    peaks = librosa.util.peak_pick(
        novelty,
        pre_max=min_gap_frames, post_max=min_gap_frames,
        pre_avg=max(1, min_gap_frames // 2),
        post_avg=max(1, min_gap_frames // 2),
        delta=float(np.std(novelty) * 0.35),
        wait=min_gap_frames,
    )
    frame_times = librosa.frames_to_time(
        np.arange(novelty.size), sr=sr, hop_length=hop
    )

    marker_beats: list[int] = []
    min_gap_beats = meter * 4
    for peak in peaks:
        candidate_time = float(frame_times[peak])
        if candidate_time <= 2 * bar_sec or candidate_time >= duration - 2 * bar_sec:
            continue
        nearest_beat = int(np.argmin(np.abs(beat_times - candidate_time)))
        bar_start = int(round(nearest_beat / meter) * meter)
        if bar_start <= 0 or bar_start >= len(beat_times):
            continue
        if not marker_beats or bar_start - marker_beats[-1] >= min_gap_beats:
            marker_beats.append(bar_start)

    starts = [float(beat_times[0])] + [float(beat_times[i]) for i in marker_beats]
    sections = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else duration
        beat_index = 0 if i == 0 else marker_beats[i - 1]
        left = max(0, int(start * sr / hop))
        right = min(novelty.size, max(left + 1, int(end * sr / hop)))
        local_mean = float(np.mean(novelty[left:right]))
        confidence = float(np.clip(local_mean / (float(np.mean(novelty)) + 1e-8), 0, 1))
        sections.append({
            "id": f"sec-{i + 1}",
            "label": f"ท่อน {i + 1}",
            "startTime": round(start, 3),
            "endTime": round(end, 3),
            "startBeat": int(beat_index),
            "startBar": int(beat_index // meter) + 1,
            "confidence": round(confidence, 2),
            "countInBars": 0 if i == 0 else 2,
        })

    beat_diffs = np.diff(beat_times)
    stable = (
        float(np.clip(1.0 - np.std(beat_diffs) / (np.mean(beat_diffs) + 1e-8), 0, 1))
        if len(beat_diffs) else 0.0
    )
    return {
        "version": 1,
        "duration": round(duration, 3),
        "bpm": round(bpm, 2),
        "meter": int(meter),
        "beatTimes": [round(float(t), 4) for t in beat_times],
        "firstBeatTime": round(float(beat_times[0]), 4),
        "downbeatOffset": round(float(beat_times[0]), 4),
        "tempoConfidence": round(stable, 2),
        "sections": sections,
        "note": "AI เสนอจังหวะและจุดเปลี่ยนเบื้องต้น กรุณาตรวจ Beat 1 และตำแหน่ง/ชื่อท่อนก่อนส่งออก",
    }
