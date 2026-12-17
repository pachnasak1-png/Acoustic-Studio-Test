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
