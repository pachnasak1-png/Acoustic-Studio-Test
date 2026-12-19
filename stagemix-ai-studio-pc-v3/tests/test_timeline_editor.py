from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "index.html"
source = HTML.read_text(encoding="utf-8")
analyzer_source = (HTML.parent / "analyzer.py").read_text(encoding="utf-8")

def require(fragment, description):
    assert fragment in source, f"Missing PC timeline invariant: {description}"

# Count-in drag stays within supported values and the analyzed beat grid.
require('const allowed=[0,1,2,4].filter(n=>n===0||n<=maxBars)', "supported Count-in bar values")
require('allowed.reduce((best,n)=>Math.abs(n-requested)<Math.abs(best-requested)?n:best,0)', "drag snaps to nearest supported Count-in")
require('if(pb>=0&&beats[pb]!=null)', "Count-in cue stays inside the beat grid")
require('Math.floor((Number(m.startBeat)-previousBeat-1)/meter)', "Count-in cannot overlap preceding section")

# Section Count-in defaults must be enabled for every AI-suggested section after the opening section.
assert '"countInBars": 0 if i == 0 else 2' in analyzer_source, "AI-generated later sections default to a two-bar Count-in"
require("m.countInBars=i===0?0:Math.min(2,maxBars)", "new or invalid later section markers default to two-bar Count-in")
require('countInBars:i===0?0:(Number(m.countInBars)||2)', "AI section Count-in values survive loading into the editor")
require("Math.abs(bpm-old/2)<.5", "half-time BPM correction preserves every second detected beat timestamp")
require("Math.abs(bpm-old*2)<1", "double-time BPM correction inserts midpoint beats without discarding detected timing")
require("analysis.tempoHalfCandidateBpm=null;analysis.tempoDoubleCandidateBpm=null;updateTempoCandidateButton()", "a used pulse candidate is cleared so it cannot be applied twice")
assert "span_intervals = (beat_times[span:] - beat_times[:-span]) / float(span)" in analyzer_source, "BPM estimate averages multiple beat intervals to reduce onset-frame quantization error"
assert "refined_grid_tempo_and_phase(" in analyzer_source and "period_candidates = np.arange(period_guess * 0.99" in analyzer_source, "half-time BPM and phase are refined jointly below the onset frame resolution"
assert "smoothed_onset = np.maximum.reduce(" in analyzer_source and "best_phase = float(phases[phase_index])" in analyzer_source, "half-time pulse phase is aligned against the complete onset envelope"
assert '"tempoHalfCandidateOffset": round(half_time_candidate_offset, 4)' in analyzer_source, "AI exports the refined half-time grid phase"
assert "suggested_song_start - previous_grid_beat <= 0.12" in analyzer_source, "Song Start snaps to Beat 1 when the first audible onset is within 120 ms"
require("Number.isFinite(Number(analysis.tempoHalfCandidateOffset))", "manual half-time selection uses the phase-refined grid from the original song")
require("const period=60/bpm;for(let i=0,t=gridOffset;t<dur", "half-time correction creates a stable beat grid at the refined pulse period")
require("analysis.firstBeatTime=gridOffset;analysis.downbeatOffset=gridOffset", "corrected half-time grid updates Beat 1 and downbeat metadata together")
require('$("beatOffset").value=gridOffset.toFixed(2)', "Beat 1 Offset input stays synchronized with the corrected grid")
require("nextBeat=beats.reduce((best,t,i)=>Math.abs(t-oldTime)<Math.abs(beats[best]-oldTime)?i:best,0)", "phase-refined half-time correction remaps section markers by their original song time")
require("nextBeat=oldBeat*2", "double-time BPM correction remaps section marker beat indices")
require("osc.disconnect();gain.disconnect()", "completed click nodes are disconnected to prevent Web Audio graph buildup")
metronome_source = (HTML.parent / "metronome-engine.js").read_text(encoding="utf-8")
require('import { StageMixMetronomeEngine } from "./metronome-engine.js"', "PC imports the single Metronome Engine")
require("function startMetronomeTransport(anchorSongTime,preserveOpeningCountIn=false,anchorContextTime=previewContext.currentTime)", "PC transport configures the central metronome at the scheduled song start")
require("engine.configure(", "Tempo, meter, Beat Grid and section markers enter one clock")
require("engine.start()", "the shared metronome starts with transport")
require("engine.scheduleCountIn(", "opening Count-in uses the shared clock")
require("metronomeEngine.setTempo(", "live tempo edits re-anchor the shared clock")
assert 'this.scheduleClick(Math.max(now + 0.005, when), (i - firstBeat) % this.meter, this.countVolume, "section-count-in", i)' in metronome_source, "Section Count-in is scheduled by the central engine"
assert 'this.scheduleClick(Math.max(now + 0.005, when), index % this.meter, this.clickVolume, "click", index)' in metronome_source, "ordinary Click is scheduled by the same engine"
assert "songTimeAt(contextTime)" in metronome_source and "contextTimeAt(songTime)" in metronome_source, "AudioContext is the common timing authority"
assert "Math.abs(this.gridAnchorSongTime + nearest * sourcePeriod - songTime) <= 0.06" in metronome_source, "nearest Beat 1 pulse is retained through media startup"
assert "this.handledSections" in metronome_source, "section Count-in cues are scheduled only once"
assert ".pause(" not in metronome_source and "currentTime =" not in metronome_source, "Metronome Engine never pauses or seeks Stem audio"
assert "scheduleMasterClick" not in source and "runMasterSectionCountIn" not in source, "legacy parallel click and section schedulers are removed"
assert "masterClickTimer" not in source and "masterSectionTimer" not in source, "PC has only one metronome scheduling timer"
require('controls preload="auto"', "PC preloads longer source stems before synchronized playback")
require("async function waitForMasterAudioReady(list,target,token)", "PC waits for all four stems to buffer the same seek position before playback")
require("audio.readyState>=3&&!audio.seeking", "PC starts only when every stem has future audio data at the requested position")
require("async function measureSoundTouchLatency()", "PC measures the SoundTouch output latency before scheduling stems")
require("async function ensureMasterAudio()", "PC decodes all four stems into AudioBuffers")
require("function scheduleMasterSources(songTime,audibleContextTime)", "PC schedules every stem on the AudioContext clock")
require("source.start(sourceStart,Math.max(0,songTime),Math.max(0,masterDuration-songTime))", "all four decoded stems share a scheduled AudioContext start and stop at the song boundary")
require("source.start(sourceStart,Math.max(0,songTime),Math.max(0,masterDuration-songTime))", "scheduled sources end at the song boundary using buffer duration, independent of tempo changes")
require("try{node.port.close()}catch{}", "replaced SoundTouch worklets release their message ports on pause, seek and loop")
assert "source.stop(sourceStart+" not in source, "live tempo changes must not leave a stale fixed source stop time"
require("startMetronomeTransport(start,openingCountInUsed,audibleStartContext)", "Metronome Beat 1 uses the same scheduled audible start as the stems")
require("function getMasterPosition()", "transport position is derived from the shared AudioContext clock")

require("engine.songTimeAt(previewContext.currentTime)", "transport and timeline read the exact same AudioContext song clock as the Metronome")
require("playhead.style.left=(getMasterPosition()/dur*100)+\"%\";", "timeline playhead initializes from the master transport position, not a stale audio element")
require('$("sectionCountOn").checked', "section Count-in can be enabled globally")
require('$("sectionCountOn").checked=false', "legacy Song Packs cannot unexpectedly trigger section Count-in; opt-in is required after import")

# Manual BPM correction keeps reference metadata aligned with the rebuilt grid.
require('analysis.firstBeatTime=first;analysis.downbeatOffset=first', "Beat 1 and downbeat metadata stay synchronized")
require('analysis.beatTimes=Array.from({length:count}', "manual BPM rebuilds the beat grid")
require('step="0.01" value="120"', "source and correction BPM controls retain fractional BPM precision")
require('Number(d.bpm).toFixed(2)', "AI-detected fractional BPM is not rounded before PC playback")
require('ความสม่ำเสมอ Beat', "beat interval regularity is not mislabeled as BPM correctness confidence")
require("tempoDoubleCandidateBpm", "plausible double-time BPM is exposed as a review candidate")
require('$("correctBpm").value=Number(d.bpm).toFixed(2);', "manual correction field starts from the same BPM as the base and playback tempo")
require('id="useTempoCandidate"', "the half/double-time alternative has a dedicated one-click control")
require('"ใช้ BPM ครึ่งจังหวะ "', "the alternative BPM control identifies half-time explicitly")
require('$("correctBpm").value=Number(candidate).toFixed(2);$("applyBpm").click()', "choosing the alternative applies the new source BPM and rebuilds Beat Grid")
require('String(analysis.bpm||manifest.baseBpm||120)', "Song Pack reopen prefers precise analysis BPM over a legacy rounded base BPM")
require('String(manifest.playBpm||manifest.analysis?.bpm||manifest.baseBpm||120)', "Song Pack without explicit play tempo defaults to precise analyzed BPM")
require("const playTempoFollowsBase=Math.abs(getMasterBpm()-old)<.05", "manual source BPM correction detects when playback tempo is still following the old base")
require('if(playTempoFollowsBase)$("playBpm").value=String(bpm)', "manual source BPM correction follows the new base unless playback tempo was independently changed")
require("const previousBaseBpm=Number(analysis.bpm),playTempoFollowsBase=Math.abs(getMasterBpm()-previousBaseBpm)<.05", "Beat Grid correction compares playback tempo with the previous source BPM")
apply_bpm_start = source.index('$("applyBpm").onclick=()=>{')
apply_bpm_end = source.index("function nudgeBeatOffset", apply_bpm_start)
apply_bpm_handler = source[apply_bpm_start:apply_bpm_end]
assert apply_bpm_handler.index("previousBaseBpm") < apply_bpm_handler.index("analysis.bpm=Number(bpm.toFixed(2))"), "BPM correction must compare against the old base before replacing it"
assert apply_bpm_handler.index("applyPCPlaybackRate()") > apply_bpm_handler.index("analysis.bpm=Number(bpm.toFixed(2))"), "BPM correction must immediately apply the corrected playback ratio"
assert "originalBeats.filter((_,i)=>i%2===0" in apply_bpm_handler, "the half-time candidate button must preserve the original irregular beat timestamps"
assert "nextBeat=Math.round(oldBeat/2)" in apply_bpm_handler, "half-time candidate correction must remap section markers to the retained beats"
assert "nextBeat=oldBeat*2" in apply_bpm_handler, "double-time candidate correction must remap section markers to inserted beats"
require("let timelineZoom=34", "DAW timeline has a controllable zoom state")
require("zoom.min=\"1\";zoom.max=\"120\"", "timeline zoom supports detailed editing and overview")
require("fit.textContent=\"Fit\"", "timeline provides a fit-to-song overview")
require("width=Math.max(320,Math.ceil(dur*timelineZoom))", "timeline Fit can shrink to the visible viewport")
require("timelineZoom=Math.max(1,Math.min(120,Math.floor((scroll.clientWidth-24)/dur)))", "Fit supports long songs without forcing an over-zoomed timeline")
require("marker.onpointerdown=e=>{if(i===0)return", "section markers can be dragged on the DAW timeline")
require("const bar=Math.max(minBar,Math.min(maxBar,Math.round(nearest/meter)))", "dragged section markers snap to a valid bar between neighbors")
require("cue.onpointerdown=e=>{e.preventDefault()", "Count-in region can be dragged on the DAW timeline")
require("const allowed=[0,1,2,4].filter(n=>n===0||n<=maxBars)", "Count-in drag only selects supported bar counts")
print("PASS: PC timeline Count-in drag bounds and manual BPM beat-reference metadata")

# Preview Gain uses Web Audio so values above 100% are audible, not silently capped
pc_html = source
require('createMediaElementSource(audio)', "preview audio is routed through Web Audio")
require('createGain()', "preview has a real gain stage")
require('setTargetAtTime(value,previewContext.currentTime,.015)', "preview gain slider applies its full 0–150% range")

# Musical key estimation, key labels, and half-semitone transposition are shared across PC and Live.
pc_live = source
require('id="baseKey"', "PC can set or override the original key")
require('id="keyDown"', "PC has a half-semitone down control")
require('id="keyUp"', "PC has a half-semitone up control")
require("function changePCTranspose(delta)", "PC transpose range is controlled in semitone steps")
require("pitch.pitchSemitones.setValueAtTime(transposeSemitones", "PC applies key shift to the SoundTouch processor")
require("key:selectedKey.root", "PC exports the original key in Song Pack metadata")
require("transposeSemitones,baseBpm", "PC exports the selected semitone offset")
live_html = HTML.parents[1] / "stagemix-ai-live-stream-v1" / "index.html"
live_source = live_html.read_text(encoding="utf-8")
assert 'id="songKeyTitle"' in live_source, "iPad displays song title followed by current key"
assert 'id="liveKeyDown"' in live_source and 'id="liveKeyUp"' in live_source, "iPad has half-semitone transpose controls"
assert "function changeLiveKey(delta)" in live_source, "iPad transpose uses semitone steps"
assert "node.pitchSemitones.setValueAtTime(transposeSemitones" in live_source, "iPad applies key shift to all SoundTouch stem nodes"
assert "manifest.transposeSemitones" in live_source, "iPad restores PC Song Pack key offset"
print("PASS: PC and iPad key detection metadata and semitone transpose controls")
pc_api = (HTML.parent / "app.py").read_text(encoding="utf-8")
pc_analyzer = (HTML.parent / "analyzer.py").read_text(encoding="utf-8")
assert '"key":base_key' in pc_api and '"transposeSemitones":transpose_semitones' in pc_api, "Song Pack API preserves original key and transpose offset"
assert '"keyLabel": detected_key_label' in pc_analyzer and "major_profile" in pc_analyzer, "AI analysis estimates major/minor musical key"
assert '"tempoTrackerBpm": round(tracker_bpm, 2)' in pc_analyzer and '"tempoDoubleCandidateBpm": round(double_time_candidate_bpm, 2) if double_time_candidate_bpm else None' in pc_analyzer and '"tempoHalfCandidateBpm": round(half_time_candidate_bpm, 2) if half_time_candidate_bpm else None' in pc_analyzer, "AI analysis exposes half-time and double-time candidate diagnostics"
assert 'app.mount("/vendor"' in pc_api, "PC serves local SoundTouch worklet assets"
print("PASS: AI key estimate and Song Pack key metadata")
require("trackConnectPromises[id]", "PC prevents duplicate AudioWorklet source creation during simultaneous initialization")

# Song Start is independently analyzed, visualized, and applied to all stems.
require("suggestedSongStartSeconds", "AI estimates first audible Song Start separately from Beat 1")
require('id="songStartInput"', "Song Start has a precise numeric control")
require('startMarker.id="songStartMarker"', "DAW timeline displays a draggable Song Start marker")
require('className="timeline-waveform"', "each stem has a waveform display")
require("audio.currentTime=start", "PC seeks all four stems to the selected Song Start")
require('async function speakStartCue(token)', "PC can speak START before Count-in")
require('await speakStartCue(token)', "spoken START is awaited before Count-in")
assert '"songStartSeconds":song_start_seconds' in pc_api, "Song Pack preserves the selected Song Start"
assert '"suggestedSongStartSeconds"' in pc_analyzer and "librosa.effects.split" in pc_analyzer, "AI estimates first audible audio independently of Beat 1"
assert 'get_waveform(job_id: str, stem: str)' in pc_api, "PC exposes actual stem waveform peak data"
live_source = live_html.read_text(encoding="utf-8")
assert "targetOffset=offset<=0?Math.max(0,Number(manifest&&manifest.songStartSeconds)||0):offset" in live_source, "iPad Live starts all stems at exported Song Start"
assert "async function speakLiveStartCue(token)" in live_source, "iPad Live can speak START before Count-in"
print("PASS: Song Start detection, waveforms, synchronized PC transport and iPad Live pre-roll")
