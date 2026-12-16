import json, sys, tempfile, wave, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as studio

def make_wav(path: Path, seconds=1, channels=2, rate=44100):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"\0\0" * channels * rate * seconds)

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); stems={}
        for key in ("vocals","drums","bass","other"):
            p=root/(key+".wav"); make_wav(p); stems[key]=str(p)
        job="packtest"
        studio.JOBS[job]={"state":"done","folder":str(root),"stems":stems,
            "infos":{k:studio.wav_info(Path(v)) for k,v in stems.items()}}
        response=studio.export_pack(job, {
            "title":"Integration Test","artist":"StageMix QA","baseBpm":120,"playBpm":96,
            "meter":4,"bars":2,"clickOn":True,"countOn":True,"clickVol":0.65,"countVol":0.7,
            "gains":{"vocals":1.0,"drums":0.9,"bass":0.8,"other":0.7}})
        pack=Path(response.path)
        with zipfile.ZipFile(pack) as z:
            names=set(z.namelist())
            assert names=={"manifest.json","stems/vocals.audio","stems/drums.audio","stems/bass.audio","stems/other.audio"}, names
            m=json.loads(z.read("manifest.json"))
            assert m["format"]=="StageMixAI" and m["version"]==1
            assert set(m["stems"])=={"vocals","drums","bass","other"}
            assert m["baseBpm"]==120 and m["playBpm"]==96 and m["meter"]==4 and m["bars"]==2
            assert m["stems"]["vocals"]["channels"]==2
            assert m["stems"]["vocals"]["sampleRate"]==44100
            assert abs(m["stems"]["vocals"]["duration"]-1)<0.001
            for key in m["stems"]:
                assert z.read(m["stems"][key]["path"])[:4]==b"RIFF"
        print("PASS: PC exporter creates StageMixAI v1 ZIP with all four valid WAV stems and compatible metadata")

if __name__=="__main__": main()
