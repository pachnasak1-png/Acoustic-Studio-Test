from pathlib import Path

HTML = Path(__file__).resolve().parents[1] / "index.html"
source = HTML.read_text(encoding="utf-8")

def require(fragment, description):
    assert fragment in source, f"Missing PC timeline invariant: {description}"

# Count-in drag stays within supported values and the analyzed beat grid.
require('const allowed=[0,1,2,4].filter(n=>n===0||n<=maxBars)', "supported Count-in bar values")
require('allowed.reduce((best,n)=>Math.abs(n-requested)<Math.abs(best-requested)?n:best,0)', "drag snaps to nearest supported Count-in")
require('if(pb>=0&&beats[pb]!=null)', "Count-in cue stays inside the beat grid")
require('Math.floor((Number(m.startBeat)-previousBeat-1)/meter)', "Count-in cannot overlap preceding section")

# Manual BPM correction keeps reference metadata aligned with the rebuilt grid.
require('analysis.firstBeatTime=first;analysis.downbeatOffset=first', "Beat 1 and downbeat metadata stay synchronized")
require('analysis.beatTimes=Array.from({length:count}', "manual BPM rebuilds the beat grid")
require("let timelineZoom=34", "DAW timeline has a controllable zoom state")
require("zoom.min=\"1\";zoom.max=\"120\"", "timeline zoom supports detailed editing and overview")
require("fit.textContent=\"Fit\"", "timeline provides a fit-to-song overview")
require("preRoll=Math.max(countingPreRollReserveSeconds()", "timeline reserves a persistent visible area before song time zero")
require("width=Math.max(320,Math.ceil((dur+preRoll)*timelineZoom))", "timeline width includes the pre-roll area")
require("timeAt=x=>(x/timelineZoom)-preRoll", "timeline converts screen coordinates back to negative pre-roll time")
require("duration=Math.max(1,Number(analysis&&analysis.duration)||masterDuration||1),pre=Math.max(countingPreRollReserveSeconds()", "timeline click seeking computes its own pre-roll coordinate space")
require("Math.max(-preRoll,Math.min(dur-initialVisual,initial+delta))", "Counting clips can be dragged into the pre-roll area")
require("el.style.left=xAt(clip.startTime)+\"px\"", "Counting clips render at their signed timeline time")
require("timelineZoom=Math.max(1,Math.min(120,Math.floor((scroll.clientWidth-24)/dur)))", "Fit includes reserved pre-roll without forcing an over-zoomed timeline")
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
assert 'app.mount("/vendor"' in pc_api, "PC serves local SoundTouch worklet assets"
print("PASS: AI key estimate and Song Pack key metadata")

# Spoken Thai Counting clips must survive export with their exact pre-roll timing.
require("async function createCountingSpeech(text,voice)", "PC generates spoken Counting clips through the TTS API")
require('readyCueGapBeats=(tokens[0]==="เตรียมเข้า"&&tokens[1]==="หนึ่ง"&&i===0)?.5:0', "only the เตรียมเข้า clip is moved earlier by half a beat")
require("undoCountingEdit()", "Counting timeline supports Undo")
require("redoCountingEdit()", "Counting timeline supports Redo")
require("countingClips:countingClips.filter", "PC includes Counting clip metadata in Song Pack export")
require("async function ensureStartCueClip()", "PC generates a separate START cue for the Live IEM output")
require('role:"start"', "PC marks the generated START clip separately")
require('voice:"en-US-GuyNeural"', "START cue uses the English neural voice")
assert 'async def create_counting_tts' in pc_api and 'async def upload_counting_clip' in pc_api, "PC API generates and uploads Counting audio"
assert '"countingClips": counting_clips' in pc_api and 'written_counting_files' in pc_api, "PC Song Pack embeds Counting audio files and metadata"

require("window.StageMixSoundTouchReady=(async()=>", "SoundTouch module import is awaited and observable")
require('const appBase=new URL("./",import.meta.url)', "SoundTouch assets resolve correctly from the actual Studio URL")
require("window.StageMixSoundTouchProcessorUrl=processorUrl.href", "AudioWorklet uses the matching local processor asset URL")
require("window.StageMixSoundTouchLoadError=error", "SoundTouch import failures preserve the actual browser error")
require("soundtouch-processor.js", "SoundTouch processor registration uses the local bundled worklet")
require("soundTouchRegistration=null", "failed SoundTouch registration can be retried without a page reload")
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
