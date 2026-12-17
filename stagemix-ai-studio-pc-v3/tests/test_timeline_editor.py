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
require("zoom.min=\"4\";zoom.max=\"120\"", "timeline zoom supports detailed editing and overview")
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
