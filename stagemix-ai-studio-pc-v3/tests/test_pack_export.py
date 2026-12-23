import json, sys, tempfile, wave, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio

def make_wav(path: Path, seconds=5, channels=2, rate=44100):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"\0\0" * channels * rate * seconds)

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); stems={}
        for key in ("vocals","drums","bass","other"):
            p=root/(key+".wav"); make_wav(p); stems[key]=str(p)
        count_id="012345abcdef";count_file=root/(count_id+".mp3");count_file.write_bytes(b"ID3"+b"\\0"*253)
        job="packtest"
        studio.JOBS[job]={"state":"done","folder":str(root),"stems":stems,
            "infos":{k:studio.wav_info(Path(v)) for k,v in stems.items()}}
        analysis={"bpm":120,"meter":4,"duration":5.0,"firstBeatTime":0.1,"downbeatOffset":0.1,
            "beatTimes":[round(0.1+i*0.5,4) for i in range(10)]}
        sections=[
            {"id":"intro","label":"Intro","startTime":0.1,"startBeat":0,"startBar":1,"countInBars":0},
            {"id":"solo-return","label":"After Solo","startTime":4.1,"startBeat":8,"startBar":3,"countInBars":1},
        ]
        response=studio.export_pack(job, {
            "title":"Integration Test","artist":"StageMix QA","key":"C","keyMode":"major","transposeSemitones":2,"baseBpm":120,"playBpm":96,
            "meter":4,"bars":2,"clickOn":True,"countOn":True,"sectionCountOn":True,
            "clickVol":0.65,"countVol":0.7,"analysis":analysis,"sections":sections,
            "gains":{"vocals":1.0,"drums":0.9,"bass":0.8,"other":0.7},\n            "countingClips":[{"id":count_id,"name":"เตรียมเข้า","label":"เตรียมเข้า","filename":count_file.name,"startTime":-2.5,"sourceStart":0,"duration":0.7,"stretchRate":1,"preRoll":True,"tts":True,"voice":"th-TH-PremwadeeNeural"}]})
        pack=Path(response.path)
        with zipfile.ZipFile(pack) as z:
            names=set(z.namelist())
            assert names=={"manifest.json","stems/vocals.audio","stems/drums.audio","stems/bass.audio","stems/other.audio",f"counting/{count_id}.mp3"}, names
            m=json.loads(z.read("manifest.json"))
            assert m["format"]=="StageMixAI" and m["version"]==1\n            assert len(m["countingClips"])==1\n            assert m["countingClips"][0]["name"]=="เตรียมเข้า" and m["countingClips"][0]["preRoll"] is True\n            assert m["countingClips"][0]["startTime"]==-2.5 and m["countingClips"][0]["path"]==f"counting/{count_id}.mp3"\n            assert z.read(f"counting/{count_id}.mp3").startswith(b"ID3")            assert set(m["stems"])=={"vocals","drums","bass","other"}
            assert m["baseBpm"]==120 and m["playBpm"]==96 and m["meter"]==4 and m["bars"]==2
            assert m["key"]=="C" and m["keyMode"]=="major" and m["transposeSemitones"]==2
            assert m["sectionCountOn"] is True
            assert m["analysis"]["bpm"]==120 and len(m["analysis"]["beatTimes"])==10
            assert m["sections"][1]["label"]=="After Solo"
            assert m["sections"][1]["startBeat"]==8 and m["sections"][1]["countInBars"]==1
            assert m["stems"]["vocals"]["channels"]==2
            assert m["stems"]["vocals"]["sampleRate"]==44100
            assert abs(m["stems"]["vocals"]["duration"]-5)<0.001
            for key in m["stems"]:
                assert z.read(m["stems"][key]["path"])[:4]==b"RIFF"
        # Reject a Count-in that reaches into the preceding section. A 2-bar
        # pickup before beat 8 would start at beat 0 and overlap the Intro.
        invalid_sections=[dict(sections[0]),dict(sections[1],countInBars=2)]
        try:
            studio.export_pack(job, {
                "title":"Invalid Count In","baseBpm":120,"playBpm":96,"meter":4,"bars":2,
                "analysis":analysis,"sections":invalid_sections,
                "gains":{"vocals":1,"drums":1,"bass":1,"other":1}})
            raise AssertionError("Overlapping section Count-in was incorrectly accepted")
        except studio.HTTPException as exc:
            assert exc.status_code == 400 and "ทับช่วงก่อนหน้า" in str(exc.detail)
        print("PASS: 4-stem export, Beat Grid, spoken Counting audio, after-solo Count-in and overlap rejection")

if __name__=="__main__": main()
