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
require_pc("function cancelFutureMasterClicks(kind=null)", "future Click events are cancelled by event type before tempo rescheduling")
require_pc("osc._stageMixWhen=when", "Click events retain their scheduled AudioContext time")
ENGINE = ROOT / "stagemix-ai-studio-pc-v3" / "metronome-engine.js"
engine_source = ENGINE.read_text(encoding="utf-8")

require_pc('import { StageMixMetronomeEngine } from "./metronome-engine.js"', "PC loads the dedicated Metronome Engine")
require_pc("window.StageMixMetronomeEngine=StageMixMetronomeEngine", "transport receives the single engine implementation")
require_pc("engine.configure(", "transport configures BPM, meter, rate and beat grid centrally")
require_pc("engine.start()", "transport starts the central metronome clock")
require_pc("engine.scheduleCountIn(", "opening Count-in uses the central engine")
require_pc("metronomeEngine.setTempo(", "live BPM edits update the central engine")
require_pc("metronomeEngine.setClickEnabled(", "Click toggle controls the central engine")
require_pc("startMetronomeTransport(t,false,target)", "seeking schedules stems and re-anchors the shared clock together")
require_pc("gridAnchorSongTime:Number(analysis?.downbeatOffset??analysis?.firstBeatTime??songStartSeconds)||0", "Beat 1 Offset anchors a uniform BPM grid")
require_pc('sections:$("sectionCountOn").checked?sections:[]', "section Count-in is supplied to the shared clock")
for fragment, description in [
    ("songTimeAt(contextTime)", "AudioContext time is the transport clock"),
    ("contextTimeAt(songTime)", "song beat positions map onto the same clock"),
    ("scheduleCountIn(", "opening and test Count-ins share the same scheduler"),
    ('"section-count-in"', "section Count-in clicks are emitted by the central scheduler"),
    ('"click"', "ordinary Click is emitted by the central scheduler"),
    ("setTempo({ bpm, rate = this.rate, anchorSongTime })", "tempo changes re-anchor without creating a second clock"),
    ("this.handledSections", "section cues are scheduled once"),
    ("this.lookAhead", "the central scheduler uses a bounded look-ahead"),
]:
    assert fragment in engine_source, f"Missing Metronome Engine invariant: {description}"

assert "setInterval(" in engine_source, "Metronome Engine owns its scheduler timer"
assert "this.gridAnchorSongTime" in engine_source and "this.beatTimes" not in engine_source, "metronome timing uses a uniform BPM grid, not transient-by-transient beat estimates"
assert "masterClickTimer" not in pc_source and "masterSectionTimer" not in pc_source, "PC must not keep parallel click or section timers"
assert "scheduleMasterClick" not in pc_source and "runMasterSectionCountIn" not in pc_source, "legacy PC schedulers must be removed"
assert "masterSectionCountInUntil" not in pc_source, "legacy click suppression state must be removed"
assert ".pause(" not in engine_source and "currentTime =" not in engine_source, "Metronome Engine must not pause or seek stems"
print("PASS: PC and Live tempo handling, central AudioContext Metronome Engine, shared Click/Count-in/Section Count-in, and no legacy parallel schedulers")
