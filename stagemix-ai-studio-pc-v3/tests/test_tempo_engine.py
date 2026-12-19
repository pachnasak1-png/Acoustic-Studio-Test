from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "stagemix-ai-live-stream-v1" / "index.html"
source = HTML.read_text(encoding="utf-8")
PROCESSOR = ROOT / "stagemix-ai-live-stream-v1" / "vendor" / "soundtouch" / "soundtouch-processor.js"
processor = PROCESSOR.read_text(encoding="utf-8")
PC_HTML = ROOT / "stagemix-ai-studio-pc-v3" / "index.html"
pc_source = PC_HTML.read_text(encoding="utf-8")

def require_pc(fragment, description):
    assert fragment in pc_source, f"Missing PC tempo-engine invariant: {description}"

def require(fragment, description):
    assert fragment in source, f"Missing tempo-engine invariant: {description}"

def require_processor(fragment, description):
    assert fragment in processor, f"Missing tempo-engine invariant: {description}"

# The Live player applies tempo to each media element. When native pitch
# preservation exists, SoundTouch handles key shifts only; otherwise it also
# compensates the media element's rate in the render thread.
require("a.playbackRate=rate", "media element receives tempo rate")
require("soundtouchNodes[id].playbackRate.setValueAtTime(nativePitchTempo?1:rate,ctx.currentTime)", "worklet avoids double pitch compensation when native pitch preservation is supported")
require("nativePitchTempo=('preservesPitch' in pitchProbe)", "Live detects native media pitch preservation capability")
require("createSoundTouchNode(id,nativePitchTempo?1:(rate||1))", "Live clears stale worklet buffers on seeks in both native and SoundTouch tempo modes")
require("audioEls[id].preservesPitch=nativePitchTempo", "Live enables native pitch preservation only when supported")
require("mediaNodes[id].connect(soundtouchNodes[id])", "each stem routes through its SoundTouch node")
require("soundtouchNodes[id].connect(gains[id])", "processed stem reaches its gain node")
require("function tempoRate(bpm){return bpm/tempoBaseBpm();}", "tempo ratio derives from original BPM")
require("function setTempoControlsLocked(locked)", "tempo controls can be locked during count-in")
require("createSoundTouchNode(id,nativePitchTempo?1:(rate||1))", "seek rebuild restores the active tempo/pitch mode")
require("underrunCount", "per-stem underrun diagnostics are exposed")
require("addEventListener('metrics'", "AudioWorklet metrics are collected per stem")
require_processor("Math.pow(2, pitchSemitones / 12) / playbackRate", "SoundTouch compensates pitch when the source rate changes")
require("Number($('bpm').value)||120)-1", "BPM down button changes exactly one BPM")
require("Number($('bpm').value)||120)+1", "BPM up button changes exactly one BPM")
require("startAt+(beatTime-preTime)/rate", "section Count-in clicks follow the selected tempo")
require("startAt+(target-preTime)/rate", "section Count-in resumes on the tempo-scaled target beat")
require("lastSectionClock=targetOffset", "section scheduler starts from the actual seek position after Song Start is applied")
require("const LOW_LATENCY_STRETCH=Object.freeze({sequenceMs:80,seekWindowMs:20,overlapMs:8})", "live player selects the measured low-latency WSOLA profile")
require("new SoundTouchNode({context:ctx,stretchParameters:LOW_LATENCY_STRETCH})", "every live stem receives the profile before its first render")
require("activeCountInStart=preTime;await runSectionCountIn(sec,targetTime,bars,meter)", "section transition remembers the exact count-in restart position")
require("ids.forEach(id=>audioEls[id]?.pause())", "all stems are silent throughout section Count-in")
require("await Promise.all(list.map(async id=>{const el=audioEls[id];el.pause();el.playbackRate=rate", "all stems pause and seek to the same section boundary before restart")
require("await Promise.all(list.map(id=>audioEls[id].play()))", "all stems restart together after the section Count-in")
require("if(!playing||sectionTransitioning||!manifest||manifest.sectionCountOn===false)return", "section Count-in is gated by playback and pack setting")

# PC preview uses native pitch preservation when available and a SoundTouch
# compensation fallback otherwise, matching the Live audio path.
require_pc('nativePCPitchTempo=("preservesPitch" in pitchProbe)', "PC detects native media pitch preservation")
require_pc("audio.preservesPitch=nativePCPitchTempo", "PC media element selects the matching pitch mode")
require_pc("pitch.playbackRate.setValueAtTime(nativePCPitchTempo?1:rate,previewContext.currentTime)", "PC avoids double pitch compensation")
require_pc("pitchNodes[id].playbackRate.setTargetAtTime(nativePCPitchTempo?1:rate,previewContext.currentTime,.025)", "PC tempo changes retain the selected pitch mode")
require_pc("function cancelFutureMasterClicks()", "future Click events are cancelled before tempo rescheduling")
require_pc("osc._stageMixWhen=when", "Click events retain their scheduled AudioContext time")
require_pc("lookAhead=.30*rate", "Click scheduler keeps a 300 ms tempo-scaled scheduling horizon")
require_pc('$("correctBpm").value=Number(d.bpm).toFixed(2);', "BPM correction field starts from the same detected BPM as the base tempo")
require_pc("a.preservesPitch=nativePCPitchTempo", "PC transport keeps native pitch mode during playback")
# PC section Count-in must leave all stems playing and schedule clicks
# against the live media clock, without pausing, seeking or restarting audio.
section_start = pc_source.index("function runMasterSectionCountIn")
section_end = pc_source.index("function setLoopA", section_start)
section_count = pc_source[section_start:section_end]
assert "const when=previewContext.currentTime+Math.max(.02,(beatTime-now)/rate)" in section_count, "section Count-in follows the current media clock"
assert "masterSectionCountInUntil=target" in section_count, "regular click scheduling is suppressed through the section entry beat"
assert "cancelFutureMasterClicks();" in section_count, "pre-scheduled regular clicks are cancelled before Count-in clicks are queued"
assert "fireMasterClick(when,i%meter,+$(\\"countVol\\").value)" in section_count, "section Count-in uses the configured Count-in volume"
assert ".pause(" not in section_count, "section Count-in never pauses any stem"
assert "currentTime=" not in section_count, "section Count-in never seeks or jumps any stem"
assert "list.map(a=>a.play())" not in section_count, "section Count-in never restarts the stems"
assert "masterSectionCountInUntil=-Infinity" in pc_source, "section click suppression is reset for a new playback session"
print("PASS: PC/Live native pitch mode, SoundTouch fallback, 1-BPM controls, tempo-scaled Count-in, 4-stem routing and underrun diagnostics")
