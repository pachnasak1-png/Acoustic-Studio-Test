from pathlib import Path

html = Path("stagemix-ai-v2-34/index.html").read_text(encoding="utf-8")
checks = {
    "per-stem Pan controls": 'id="pan_' in html,
    "StereoPannerNode used for each backing stem": "ctx.createStereoPanner()" in html,
    "backing left channel path": "split.connect(merger,0,0)" in html,
    "backing right channel path": "split.connect(merger,1,1)" in html,
    "cue bus isolated to output R": "cue.connect(merger,0,1)" in html,
    "Click follows exported Beat Grid": "db.analysis.beatTimes" in html and "beatAt(beatNo)" in html,
    "Click Beat Grid is offset by Song Start and playback rate": "sourcePosition=countingSongStartSeconds+offset*rate" in html,
    "PC Counting manifest read": "Array.isArray(m.countingClips)?m.countingClips:[]" in html,
    "Counting clip audio decoded": "cueBuffers[clip.id]=buffer" in html,
    "Counting audio routed to cue bus": 'gain.connect(clip.role==="start"?startGain:countGain)' in html,
    "Song Start offset applied to stems": "countingSongStartSeconds+offset*rate" in html,
    "Counting included in RAM budget": "counting.reduce((n,c)=>n+Math.ceil(Number(c.duration)*ctx.sampleRate*2*4),0)" in html,
    "Counting clips cleaned up on pack reset": "countingClips=[];countingSongStartSeconds=0" in html,
    "START cue clip is delayed before Count-in": "startCueDuration+Math.max(countDuration,voiceLead+.05)" in html,
    "Count-in tones begin after START voice": "tone(now+startCueDuration+(startCueDuration>0?.05:0)+delay+i*beat" in html,
    "START cue role is validated": '!["counting","start"].includes(c.role)' in html,
    "Only one START cue is allowed": 'clips.filter(c=>c&&c.role==="start").length>1' in html,
    "START cue volume is validated": "c.volume>1.5" in html,
    "START voice has independent volume gain": "startGain.connect(cue)" in html,
    "START bypasses Count-in volume control": 'gain.connect(clip.role==="start"?startGain:countGain)' in html,
}
failed = [name for name, ok in checks.items() if not ok]
for name, ok in checks.items():
    print(("PASS " if ok else "FAIL ") + name)
if failed:
    raise SystemExit("V2.34 audio contract failures: " + ", ".join(failed))
