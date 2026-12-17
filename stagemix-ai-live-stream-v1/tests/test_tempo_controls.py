from pathlib import Path


def test_live_tempo_buttons_change_exactly_one_bpm():
    source = (Path(__file__).resolve().parents[1] / "index.html").read_text(encoding="utf-8")
    assert "(Number($('bpm').value)||120)-1" in source
    assert "(Number($('bpm').value)||120)+1" in source
    assert "Math.max(40," in source
    assert "Math.min(240," in source
    assert "· ปุ่มเพิ่ม/ลดครั้งละ 1 BPM" in source
    assert "+5" not in source and "-5" not in source
