from __future__ import annotations

def analyze_song(path: str, meter: int = 4, drum_path: str | None = None, rhythm_paths: dict[str, str] | None = None) -> dict:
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
    # Analyze the full mix on every song. Available stems are additional evidence,
    # never a requirement: a song without drums must still be analyzable.
    rhythm_inputs: list[tuple[str, object]] = [("full_mix", y)]
    supplied_paths = dict(rhythm_paths or {})
    if drum_path and "drums" not in supplied_paths:
        supplied_paths["drums"] = drum_path
    for source_name in ("drums", "bass", "other", "vocals"):
        source_path = supplied_paths.get(source_name)
        if not source_path:
            continue
        try:
            stem_y, _ = librosa.load(source_path, sr=sr, mono=True)
            if stem_y.size < sr * 8 or abs((stem_y.size / sr) - duration) > 0.25:
                continue
            rhythm_inputs.append((source_name, stem_y))
        except (OSError, ValueError):
            # A missing/unreadable optional stem must not block full-mix analysis.
            continue
    # A 256-sample hop gives beat timestamps finer than the old 23 ms grid;
    # the coarser grid caused measurable BPM bias at faster tempos.
    hop = 256

    def normalized_onset(audio: object) -> np.ndarray:
        envelope = librosa.onset.onset_strength(y=audio, sr=sr, hop_length=hop)
        reference = float(np.percentile(envelope, 95)) if envelope.size else 0.0
        if not np.isfinite(reference) or reference <= 1e-8:
            return np.zeros_like(envelope, dtype=np.float32)
        return np.clip(envelope / reference, 0.0, 2.0).astype(np.float32)

    mix_onset = normalized_onset(y)
    stem_envelopes = [
        (name, normalized_onset(audio))
        for name, audio in rhythm_inputs if name != "full_mix"
    ]
    active_stems = [
        (name, env) for name, env in stem_envelopes
        if env.size and float(np.max(env)) > 0.05
    ]
    if active_stems:
        # The strongest transient evidence across the available stems is blended
        # with the original mix, so a weak/sparse drum stem cannot dominate.
        common_length = min([mix_onset.size] + [env.size for _, env in active_stems])
        stem_onset = np.maximum.reduce([env[:common_length] for _, env in active_stems])
        onset = (0.45 * mix_onset[:common_length] + 0.55 * stem_onset).astype(np.float32)
        rhythm_sources = ["full_mix"] + [name for name, _ in active_stems]
    else:
        onset = mix_onset
        rhythm_sources = ["full_mix"]
    rhythm_source = "+".join(rhythm_sources)
    # Use the fused full-mix/optional-stem onset envelope built above.
    tempo_arr, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset, sr=sr, hop_length=hop,
        units="frames", trim=False
    )
    tempo_values = np.asarray(tempo_arr).reshape(-1)
    librosa_tempo = float(tempo_values[0]) if tempo_values.size else 0.0
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop)
    beat_times = beat_times[(beat_times >= 0) & (beat_times < duration)]
    # Estimate the first audible region independently of Beat 1. This is a
    # reviewable Song Start suggestion, not a replacement for the downbeat.
    audible_regions = librosa.effects.split(y, top_db=55, frame_length=2048, hop_length=hop)
    suggested_song_start = float(audible_regions[0][0] / sr) if len(audible_regions) else 0.0
    if len(beat_times) < 8:
        raise ValueError("AI หา BPM/Beat ที่น่าเชื่อถือไม่พบ กรุณาตรวจเพลงหรือกำหนด BPM เอง")

    # The global librosa tempo estimate can disagree with the beat tracker
    # (especially at half/double time). The exported BPM must describe the
    # actual beat grid that the player and count-in will follow, so derive it
    # from the robust median spacing between consecutive detected beats.
    beat_intervals = np.diff(beat_times)
    # A single beat interval is quantized to the onset-envelope hop (11.6 ms
    # at hop=256), which can bias a fast/subdivision tempo by several tenths
    # of a BPM. Use robust multi-beat spans to average timestamp quantization
    # and local onset jitter before deriving the tempo.
    span = min(8, max(4, len(beat_times) // 10))
    span_intervals = (beat_times[span:] - beat_times[:-span]) / float(span)
    valid_intervals = span_intervals[
        np.isfinite(span_intervals)
        & (span_intervals >= 60.0 / 240.0)
        & (span_intervals <= 60.0 / 40.0)
    ]
    if len(valid_intervals) < 7:
        raise ValueError("AI พบ Beat ไม่เพียงพอสำหรับคำนวณ BPM กรุณากำหนด BPM เอง")
    median_interval = float(np.median(valid_intervals))
    tracker_bpm = 60.0 / median_interval
    bpm = tracker_bpm
    double_time_candidate_bpm = None

    # Refine a candidate pulse and its phase jointly against the full onset
    # envelope. Searching a fractional period and phase avoids both integer-hop
    # BPM bias and a first-beat timestamp that is early/late by one onset frame.
    def refined_grid_tempo_and_phase(period_guess: float) -> tuple[float, float]:
        frame_seconds = hop / float(sr)
        frame_indices = np.arange(onset.size, dtype=np.int64)
        smoothed_onset = np.maximum.reduce([
            onset[np.clip(frame_indices + shift, 0, onset.size - 1)]
            for shift in (-2, -1, 0, 1, 2)
        ])
        best_period, best_phase, best_score = period_guess, 0.0, -1.0
        period_candidates = np.arange(period_guess * 0.99, period_guess * 1.01 + 0.00005, 0.0001)
        phase_step = frame_seconds / 4.0
        for period in period_candidates:
            phases = np.arange(0.0, period, phase_step, dtype=np.float64)
            beat_numbers = np.arange(max(1, int(duration / period)), dtype=np.float64)
            indices = np.rint(
                (phases[:, None] + beat_numbers[None, :] * period) / frame_seconds
            ).astype(np.int64)
            valid = indices < smoothed_onset.size
            values = smoothed_onset[np.clip(indices, 0, smoothed_onset.size - 1)]
            counts = np.maximum(1, np.sum(valid, axis=1))
            scores = np.sum(values * valid, axis=1) / counts
            phase_index = int(np.argmax(scores))
            if float(scores[phase_index]) > best_score:
                best_period = float(period)
                best_phase = float(phases[phase_index])
                best_score = float(scores[phase_index])
        return 60.0 / best_period, best_phase

    # Librosa can lock to every second beat in fast material with alternating
    # accents (for example, a 180 BPM pulse may be tracked at 90 BPM). Compare
    # onset periodicity at the tracked interval and its half-period. Because
    # eighth-note subdivisions can look exactly like a faster beat, expose a
    # plausible double-time alternative for review instead of silently changing
    # the user's meter/pulse interpretation.
    def onset_period_score(candidate_bpm: float) -> float:
        lag = int(round((60.0 / candidate_bpm) * sr / hop))
        if lag < 2 or lag >= onset.size - 2:
            return 0.0
        scores = []
        for candidate_lag in range(max(2, lag - 1), min(onset.size - 1, lag + 2)):
            left = onset[:-candidate_lag].astype(np.float64)
            right = onset[candidate_lag:].astype(np.float64)
            left -= np.mean(left)
            right -= np.mean(right)
            denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
            if denominator > 1e-12:
                scores.append(float(np.dot(left, right) / denominator))
        return max(scores, default=0.0)

    # Correct an octave-high tracker lock when the slower pulse has materially
    # stronger periodic evidence. This is deliberately conservative: ordinary
    # 120 BPM grooves also correlate at 60 BPM, so require a clear score margin.
    if 100 <= tracker_bpm <= 160:
        fast_pulse_score = onset_period_score(tracker_bpm)
        slow_pulse_score = onset_period_score(tracker_bpm / 2.0)
        if slow_pulse_score > 0.25 and slow_pulse_score > fast_pulse_score * 1.15:
            tracker_bpm = tracker_bpm / 2.0
            bpm = tracker_bpm

    if 40 <= tracker_bpm <= 120 and tracker_bpm * 2 <= 240:
        base_pulse_score = onset_period_score(tracker_bpm)
        double_pulse_score = onset_period_score(tracker_bpm * 2)
        if double_pulse_score > 0.25 and double_pulse_score > base_pulse_score * 1.01:
            double_time_candidate_bpm = tracker_bpm * 2

    # The inverse ambiguity also occurs: a dense eighth-note pattern can make
    # a 90 BPM song track near 180 BPM. Surface the half-time pulse as a review
    # candidate when its periodicity remains strong, but never select it silently.
    half_time_candidate_bpm = None
    half_time_candidate_offset = None
    if 130 <= tracker_bpm <= 240 and tracker_bpm / 2 >= 40:
        base_pulse_score = onset_period_score(tracker_bpm)
        half_pulse_score = onset_period_score(tracker_bpm / 2)
        if half_pulse_score > 0.25 and half_pulse_score >= base_pulse_score * 0.85:
            half_time_candidate_bpm, half_time_candidate_offset = refined_grid_tempo_and_phase(
                60.0 / (tracker_bpm / 2)
            )
            # Start playback on the pulse when the first audible sample is only
            # a short pickup/leading-silence distance after that beat. This lets
            # the first Click coincide with the source instead of being skipped
            # because Song Start is a few frames after Beat 1.
            candidate_period = 60.0 / half_time_candidate_bpm
            previous_grid_beat = half_time_candidate_offset + np.floor(
                (suggested_song_start - half_time_candidate_offset) / candidate_period
            ) * candidate_period
            if 0 <= previous_grid_beat <= suggested_song_start and suggested_song_start - previous_grid_beat <= 0.12:
                suggested_song_start = float(previous_grid_beat)

    if not 40 <= bpm <= 240:
        raise ValueError("AI ประเมิน BPM อยู่นอกช่วง 40–240 กรุณากำหนด BPM เอง")

    # Fit pulse period and phase against the fused rhythmic evidence. The periodic
    # phase lets the grid be extrapolated backward to the song beginning.
    refined_bpm, refined_phase = refined_grid_tempo_and_phase(60.0 / tracker_bpm)
    if 40 <= refined_bpm <= 240:
        bpm = refined_bpm
        period = 60.0 / bpm
        first_index = int(np.ceil((0.0 - refined_phase) / period))
        last_index = int(np.floor((duration - 1e-6 - refined_phase) / period))
        beat_times = refined_phase + np.arange(first_index, last_index + 1, dtype=np.float64) * period
        beat_times = beat_times[(beat_times >= 0) & (beat_times < duration)]
    if len(beat_times) < 8:
        raise ValueError("AI หา Beat Grid จากเสียงเพลงได้ไม่เพียงพอ กรุณาตรวจจังหวะหรือกำหนด BPM เอง")

    # Chroma novelty suggests possible arrangement changes, not semantic labels.
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop)
    # Estimate the musical key from the song-wide chroma profile; users can override it in PC.
    key_names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    major_profile = np.asarray([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
    minor_profile = np.asarray([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)
    chroma_profile = np.mean(chroma, axis=1).astype(np.float64)
    centered_profile = chroma_profile - np.mean(chroma_profile)
    key_candidates = []
    for mode, template in (("major", major_profile), ("minor", minor_profile)):
        for root in range(12):
            rotated = np.roll(template, root)
            centered_template = rotated - np.mean(rotated)
            denom = float(np.linalg.norm(centered_profile) * np.linalg.norm(centered_template))
            score = float(np.dot(centered_profile, centered_template) / denom) if denom > 1e-12 else 0.0
            key_candidates.append((score, root, mode))
    key_candidates.sort(reverse=True)
    best_key_score, key_root, key_mode = key_candidates[0]
    key_margin = max(0.0, best_key_score - key_candidates[1][0])
    detected_key = key_names[key_root]
    detected_key_label = f"{detected_key} {key_mode}"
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
        "tempoTrackerBpm": round(tracker_bpm, 2),
        "rhythmSource": rhythm_source,
        "rhythmSources": rhythm_sources,
        "drumPhaseFit": "drums" in rhythm_sources,
        "tempoDoubleCandidateBpm": round(double_time_candidate_bpm, 2) if double_time_candidate_bpm else None,
        "tempoHalfCandidateBpm": round(half_time_candidate_bpm, 2) if half_time_candidate_bpm else None,
        "tempoHalfCandidateOffset": round(half_time_candidate_offset, 4) if half_time_candidate_offset is not None else None,
        "meter": int(meter),
        "beatTimes": [round(float(t), 4) for t in beat_times],
        "firstBeatTime": round(float(beat_times[0]), 4),
        "suggestedSongStartSeconds": round(suggested_song_start, 4),
        "downbeatOffset": round(float(beat_times[0]), 4),
        "tempoConfidence": round(stable, 2),
        "key": detected_key,
        "keyMode": key_mode,
        "keyLabel": detected_key_label,
        "keyConfidence": round(float(np.clip(key_margin * 4.0, 0, 1)), 2),
        "sections": sections,
        "note": "AI เสนอจังหวะและจุดเปลี่ยนเบื้องต้น กรุณาตรวจ Beat 1 และตำแหน่ง/ชื่อท่อนก่อนส่งออก",
    }
