import json
from pathlib import Path


def test_live_click_scheduler_skips_late_beats_and_uses_a_longer_lookahead():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    assert "if(when<now-.035)return null" in source
    assert "o._stageMixWhen=t" in source
    assert "nowSong=playbackClock(),lookAhead=.35" in source
    assert "const t=Math.max(now,when)" in source


def test_live_tempo_buttons_change_exactly_one_bpm():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    assert "(Number($('bpm').value)||120)-1" in source
    assert "(Number($('bpm').value)||120)+1" in source
    assert "Math.max(40," in source
    assert "Math.min(240," in source
    assert "· ปุ่มเพิ่ม/ลดครั้งละ 1 BPM" in source
    assert "+5" not in source and "-5" not in source


def test_initial_count_in_runs_after_all_stems_are_seek_ready():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    start = source.index("async function playFrom(offset)")
    end = source.index("function startSectionCountIns()", start)
    play_from = source[start:end]
    seek_all = play_from.index("await Promise.all(list.map(async id=>")
    count_in = play_from.index("await runPreRoll(token)")
    play_all = play_from.index("await Promise.all(list.map(id=>audioEls[id].play()))")
    assert seek_all < count_in < play_all
    assert "resetWorkletsForSeek(rate)" in play_from


def test_section_count_in_prepares_all_stems_before_count_starts():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    start = source.index("async function runSectionCountIn(")
    end = source.index("\nfunction scheduleClickBeat", start)
    section = source[start:end]
    reset = section.index("resetWorkletsForSeek(rate)")
    seek_all = section.index("await Promise.all(list.map(async id=>")
    count_start = section.index("const startAt=ctx.currentTime+.12")
    schedule_clicks = section.index("scheduleClickBeat(")
    wait_count = section.index("while(ctx.currentTime<resumeClock")
    play_all = section.index("await Promise.all(list.map(id=>audioEls[id].play()))")
    assert reset < seek_all < count_start < schedule_clicks < wait_count < play_all
    assert "await seekAudioTo(el,resumeAt)" in section


def test_pause_and_stop_cancel_pending_section_count_in():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    pause_start = source.index("$('pause').onclick=")
    stop_start = source.index("$('stop').onclick=", pause_start)
    pause_handler = source[pause_start:stop_start]
    stop_start = source.index("function stop()")
    stop_end = source.index("function masterAudio()", stop_start)
    stop_function = source[stop_start:stop_end]
    section_start = source.index("async function runSectionCountIn(")
    section_end = source.index("\nfunction scheduleClickBeat", section_start)
    section = source[section_start:section_end]
    assert "transportToken++" in pause_handler
    assert "countingIn=false" in pause_handler and "sectionTransitioning=false" in pause_handler
    assert "activeCountInStart=null" in pause_handler
    assert "transportToken++" in stop_function
    assert "countingIn=false" in stop_function and "sectionTransitioning=false" in stop_function
    assert section.count("if(token!==transportToken)return") >= 3
    assert "scheduledCueNodes.forEach" in pause_handler and "scheduledCueNodes=[]" in pause_handler
    assert "scheduledCueNodes.forEach" in stop_function and "scheduledCueNodes=[]" in stop_function


def test_soundtouch_reports_startup_ready_and_runtime_underruns():
    root = Path(__file__).resolve().parents[1]
    processor = (root / "vendor/soundtouch/soundtouch-processor.js").read_text(encoding="utf-8")
    node = (root / "vendor/soundtouch/SoundTouchNode.js").read_text(encoding="utf-8")
    live = (root / "index.html").read_text(encoding="utf-8")
    assert "_startupComplete = false" in " ".join(processor.split()), "SoundTouch startup state flag missing"
    assert "if (this._startupComplete && available < frameCount) this._underrunCount++" in " ".join(processor.split()), "Runtime underrun counter missing"
    assert "result.toExtract >= result.frameCount" in processor
    assert 'type: "ready"' in processor
    assert "this.dispatchEvent(new CustomEvent('ready'" in node
    assert "node.addEventListener('ready'" in live
    assert "this._blockCount % 20 === 0" in processor


def test_live_app_shell_is_cached_for_offline_launch():
    root = Path(__file__).resolve().parents[1]
    source = (root / "index.html").read_text(encoding="utf-8")
    manifest = json.loads((root / "manifest.webmanifest").read_text(encoding="utf-8"))
    worker = (root / "sw.js").read_text(encoding="utf-8")
    assert manifest["start_url"] == "./index.html"
    assert manifest["scope"] == "./"
    assert 'rel="manifest" href="./manifest.webmanifest"' in source
    assert 'navigator.serviceWorker.register("./sw.js")' in source
    assert 'id="offlineStatus"' in source
    assert "พร้อมใช้งานออฟไลน์" in source
    assert 'cache.addAll(APP_SHELL)' in worker
    assert '"./vendor/soundtouch/index.js"' in worker
    assert '"./vendor/soundtouch/processOffline.js"' in worker
    assert '"./vendor/soundtouch/SoundTouchNode.js"' in worker
    assert '"./vendor/soundtouch/constants.js"' in worker
    assert '"./vendor/soundtouch/soundtouch-processor.js"' in worker
    assert 'request.mode === "navigate"' in worker
    assert 'caches.match(indexUrl)' in worker
    assert "self.clients.claim()" in worker


def test_runtime_tempo_diagnostics_accept_native_pitch_worklet_rate():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    assert "expectedWorkletRate=nativePitchTempo?1:rate" in source
    assert "Math.abs(x.worklet-expectedWorkletRate)>.002" in source
    assert "Math.abs(x.worklet-rate)>.002" not in source


if __name__ == "__main__":
    test_live_click_scheduler_skips_late_beats_and_uses_a_longer_lookahead()\n    test_live_tempo_buttons_change_exactly_one_bpm()
    test_initial_count_in_runs_after_all_stems_are_seek_ready()
    test_section_count_in_prepares_all_stems_before_count_starts()
    test_pause_and_stop_cancel_pending_section_count_in()
    test_soundtouch_reports_startup_ready_and_runtime_underruns()
    test_live_app_shell_is_cached_for_offline_launch()
    test_runtime_tempo_diagnostics_accept_native_pitch_worklet_rate()
    print("PASS: 1-BPM controls, Count-in cancellation, native-pitch diagnostics, SoundTouch and offline app shell")
