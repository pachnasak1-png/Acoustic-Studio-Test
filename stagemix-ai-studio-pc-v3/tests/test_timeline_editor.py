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
require("Math.abs(anchor+nearest*period-Number(time))<=.06", "PC Metronome preserves the nearest Beat 1 grid pulse when media startup advances by up to 60 ms")
require("beatTime>=nowSong-.06", "PC Click never fires a beat more than 60 ms after its grid position")
require("function scheduleMasterClick(firstBeatIndex=null)", "PC Click scheduler accepts a pre-scheduled first beat")
require("function getMetronomePeriod(){return 60/getMasterBpm()}", "Count-in and live Metronome share the exact playback BPM interval")
require("const rate=masterRate(),grid=getMetronomeGrid(),period=grid.period", "live Click uses the same BPM grid transformed by the actual stem playback rate")
require("const detectedNext=getMetronomeBeatIndexAt(currentSongTime)", "live Click phase is anchored to Beat 1 Offset rather than AI-detected transient timing")

require("firstBeatIndex+1:null", "PC Click does not duplicate the first beat after synchronized playback start")
require("fireMasterClick(previewContext.currentTime+.02", "PC schedules the first click alongside the four media play calls")
require('controls preload="auto"', "PC preloads longer source stems before synchronized playback")
require("async function waitForMasterAudioReady(list,target,token)", "PC waits for all four stems to buffer the same seek position before playback")
require("audio.readyState>=3&&!audio.seeking", "PC starts only when every stem has future audio data at the requested position")
require("if(!await waitForMasterAudioReady(list,start,token))return", "main transport waits for all four stems before Count-in and playback")
require('if(!await waitForMasterAudioReady(list,target,token)){if(token!==masterTestToken)return;throw Error("เตรียมตำแหน่งเข้าท่อนไม่สำเร็จ")}', "section Count-in fails visibly if the destination is not ready")
require("list.forEach(a=>{a.pause();a.currentTime=target;a.playbackRate=rate})", "section target is prebuffered at the active playback rate before Count-in")
require("scheduleMasterClick(startBeat+1)", "section transition schedules the next grid beat without duplicating the first beat")
require("fireMasterClick(previewContext.currentTime+.02,startBeat%meter", "section transition aligns the first click with the resumed audio")
require("for(const sec of sections)", "the live transport monitor checks every section marker")
require('$("sectionCountOn").checked', "section Count-in can be enabled globally")
require('$("sectionCountOn").checked=false', "legacy Song Packs cannot unexpectedly trigger a section rewind; opt-in is required after import")

# Section Count-in parks all stems at the destination once, runs the metronome
# count on the shared AudioContext clock, then starts the stems without a second seek.
require("list.forEach(a=>{a.pause();a.currentTime=target;a.playbackRate=rate})", "section Count-in prepares all stems at the destination before counting")
require("const countEndAt=startAt+(target-pre)/rate", "section Count-in ends exactly on the destination beat at the active tempo")
require("const playPromises=list.map(a=>a.play())", "all four stems start together immediately after the final Count-in beat")
require("masterSectionBusy=true;masterPlaying=false;cancelMasterClicks()", "section Count-in pauses transport and cancels the previous click schedule")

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
require("a.currentTime=start", "PC seeks all four stems to the selected Song Start")
require('async function speakStartCue(token)', "PC can speak START before Count-in")
require('await speakStartCue(token)', "spoken START is awaited before Count-in")
assert '"songStartSeconds":song_start_seconds' in pc_api, "Song Pack preserves the selected Song Start"
assert '"suggestedSongStartSeconds"' in pc_analyzer and "librosa.effects.split" in pc_analyzer, "AI estimates first audible audio independently of Beat 1"
assert 'get_waveform(job_id: str, stem: str)' in pc_api, "PC exposes actual stem waveform peak data"
live_source = live_html.read_text(encoding="utf-8")
assert "targetOffset=offset<=0?Math.max(0,Number(manifest&&manifest.songStartSeconds)||0):offset" in live_source, "iPad Live starts all stems at exported Song Start"
assert "async function speakLiveStartCue(token)" in live_source, "iPad Live can speak START before Count-in"
print("PASS: Song Start detection, waveforms, synchronized PC transport and iPad Live pre-roll")
