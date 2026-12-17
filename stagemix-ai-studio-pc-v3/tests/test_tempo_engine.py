from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "index.html"
source = HTML.read_text(encoding="utf-8")

def require(fragment, description):
    assert fragment in source, f"Missing tempo-engine invariant: {description}"

# Each stem must be processed independently by SoundTouch while its media
# element advances at the requested rate. The worklet compensates pitch using
# the same rate parameter (documented in SoundTouchNode.js).
require("a.playbackRate=rate", "media element receives tempo rate")
require("soundtouchNodes[id].playbackRate.setValueAtTime(rate,ctx.currentTime)", "worklet receives matching tempo rate")
require("this", "HTML source loaded") if False else None
require("mediaNodes[id].connect(soundtouchNodes[id])", "each stem routes through its SoundTouch node")
require("soundtouchNodes[id].connect(gains[id])", "processed stem reaches its gain node")
require("function tempoRate(bpm){return bpm/tempoBaseBpm();}", "tempo ratio derives from original BPM")
require("function setTempoControlsLocked(locked)", "tempo controls can be locked during count-in")
require("createSoundTouchNode(id,rate||1)", "seek rebuild restores the active tempo rate")
require("underrunCount", "per-stem underrun diagnostics are exposed")
require("addEventListener('metrics'", "AudioWorklet metrics are collected per stem")
print("PASS: tempo rate path, per-stem SoundTouch routing, count-in lock and underrun diagnostics")
