from pathlib import Path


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


if __name__ == "__main__":
    test_live_tempo_buttons_change_exactly_one_bpm()
    test_initial_count_in_runs_after_all_stems_are_seek_ready()
    test_section_count_in_prepares_all_stems_before_count_starts()
    test_pause_and_stop_cancel_pending_section_count_in()
    print("PASS: 1-BPM controls, initial and section Count-in readiness, and pause/stop cancellation")
