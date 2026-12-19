import json
import math
import struct
import tempfile
import threading
import wave
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright


IDS = ("vocals", "drums", "bass", "other")
RATE = 44100
SECONDS = 220
FRAMES = RATE * SECONDS


def create_pack(path: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        stems = {}
        for index, stem in enumerate(IDS):
            wav_path = work / f"{stem}.wav"
            with wave.open(str(wav_path), "wb") as out:
                out.setnchannels(2)
                out.setsampwidth(2)
                out.setframerate(RATE)
                # Use a real 440 Hz stereo signal, repeated for the long-pack storage test.
                # The WebKit test measures the resulting Live output after a +3 semitone shift.
                tone = bytearray()
                for sample_index in range(RATE):
                    sample = int(2500 * math.sin(2 * math.pi * 440 * sample_index / RATE))
                    tone.extend(struct.pack("<hh", sample, sample))
                one_second = bytes(tone)
                for _ in range(SECONDS):
                    out.writeframesraw(one_second)
            stems[stem] = {
                "path": f"stems/{stem}.audio",
                "frames": FRAMES,
                "sampleRate": RATE,
                "channels": 2,
                "duration": SECONDS,
                "gain": 1,
            }

        manifest = {
            "format": "StageMixAI",
            "version": 1,
            "title": "WebKit Live Smoke Test",
            "key": "C",
            "keyMode": "major",
            "transposeSemitones": 0,
            "baseBpm": 120,
            "playBpm": 120,
            "meter": 4,
            "bars": 1,
            "songStartSeconds": 2.25,
            "startVoiceOn": False,
            "clickOn": True,
            "countOn": True,
            "sectionCountOn": True,
            "stems": stems,
            "analysis": {
                "bpm": 120,
                "meter": 4,
                "duration": SECONDS,
                "beatTimes": [i * 0.5 for i in range(SECONDS * 2)],
            },
            "sections": [
                {"label": "Intro", "startTime": 0, "startBeat": 0, "startBar": 1, "countInBars": 0},
                {"label": "Verse", "startTime": 7, "startBeat": 14, "startBar": 4, "countInBars": 1},
            ],
        }
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
            for stem in IDS:
                archive.write(work / f"{stem}.wav", f"stems/{stem}.audio")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as td:
        pack_path = Path(td) / "webkit-smoke.stagemix"
        create_pack(pack_path)
        assert 150_000_000 <= pack_path.stat().st_size <= 160_000_000, pack_path.stat().st_size

        handler = partial(QuietHandler, directory=str(repo_root))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        errors = []
        console_errors = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.webkit.launch()
                page = browser.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
                response = page.goto(f"http://127.0.0.1:{server.server_port}/stagemix-ai-live-stream-v1/", wait_until="load")
                assert response and response.status == 200
                assert page.locator("#pack").count() == 1
                storage_estimate = page.evaluate("async () => navigator.storage && navigator.storage.estimate ? await navigator.storage.estimate() : null")
                print("WEBKIT STORAGE ESTIMATE:", storage_estimate)

                page.locator("#pack").set_input_files(str(pack_path))
                try:
                    page.wait_for_function(
                        "() => { const s=document.querySelector('#importStatus').textContent; "
                        "return s.includes('นำเข้า') && !s.startsWith('นำเข้าไม่สำเร็จ:') "
                        "&& (s.includes('สำเร็จ') || s.includes('พร้อมเล่นแล้ว')); }",
                        timeout=30000,
                    )
                except Exception:
                    print("IMPORT STATUS:", page.locator("#importStatus").inner_text())
                    print("PLAY STATUS:", page.locator("#playStatus").inner_text())
                    print("PAGE ERRORS:", errors)
                    print("CONSOLE ERRORS:", console_errors)
                    raise
                page.wait_for_function(
                    "() => document.querySelector('#libraryStatus').textContent.includes('1 เพลงในคลัง') "
                    "|| document.querySelector('#importStatus').textContent.includes('บันทึกเข้าคลังไม่สำเร็จ')",
                    timeout=90000,
                )
                import_status = page.locator("#importStatus").inner_text()
                assert "บันทึกเข้าคลังไม่สำเร็จ" not in import_status, import_status
                assert page.locator("#playStatus").inner_text().find("พร้อมเล่น") >= 0
                assert page.locator("#arrangementStatus").inner_text().find("Intro") >= 0
                page.locator("#library .song button").filter(has_text="เพิ่มคิว").click()
                page.wait_for_function(
                    "() => document.querySelector('#setlistStatus').textContent.includes('1 เพลงใน Setlist')",
                    timeout=10000,
                )
                page.evaluate("""() => {
                    window.__liveSongStartSeekOffsets = [];
                    const descriptor = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "currentTime");
                    Object.defineProperty(HTMLMediaElement.prototype, "currentTime", {
                        configurable: true,
                        get() { return descriptor.get.call(this); },
                        set(value) {
                            if (Math.abs(Number(value) - 2.25) < .001) {
                                window.__liveSongStartSeekOffsets.push(Number(value));
                                window.__liveFirstAudio = this;
                                window.__liveAudioElements = window.__liveAudioElements || [];
                                if (!window.__liveAudioElements.includes(this)) window.__liveAudioElements.push(this);
                            }
                            return descriptor.set.call(this, value);
                        }
                    });
                }""")
                # Capture the Live master output node when its AudioContext is created.
                # Module-scoped variables are intentionally not exposed on window.
                page.evaluate("""() => {
                    window.__liveMasterOutput = null;
                    window.__originalAudioNodeConnect = AudioNode.prototype.connect;
                    AudioNode.prototype.connect = function(destination, ...args) {
                        if (this.constructor.name === "GainNode" &&
                            destination && destination.constructor.name === "DynamicsCompressorNode") {
                            window.__liveMasterOutput = this;
                        }
                        return window.__originalAudioNodeConnect.call(this, destination, ...args);
                    };
                }""")
                page.locator("#setlist .song button").filter(has_text="เล่น").click()
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=15000,
                )
                live_start_positions = page.evaluate("() => window.__liveSongStartSeekOffsets")
                assert len(live_start_positions) >= 4 and all(abs(value - 2.25) < .001 for value in live_start_positions), live_start_positions
                page.locator("#stop").click()
                page.wait_for_function(
                    "() => [...document.querySelectorAll('audio')].every(a => a.paused)",
                    timeout=10000,
                )

                # Exercise source-to-target key selection on iPad Live.
                assert "WebKit Live Smoke Test — Key: C major" in page.locator("#songKeyTitle").inner_text()
                page.locator("#liveKeyChoose").click()
                page.locator("#liveKeyOptions button").filter(has_text="D Major").click()
                assert "WebKit Live Smoke Test — Key: D major" in page.locator("#songKeyTitle").inner_text()
                page.locator("#liveKeyUp").click()
                assert "WebKit Live Smoke Test — Key: Eb major" in page.locator("#songKeyTitle").inner_text()
                assert page.locator("#liveKeyShift").inner_text() == "+3 st"
                page.locator("#liveKeyReset").click()
                assert "WebKit Live Smoke Test — Key: C major" in page.locator("#songKeyTitle").inner_text()

                # Exercise PC's popup and inline title-key label in the same WebKit run.
                pc_page = browser.new_page()
                pc_vendor = repo_root / "stagemix-ai-studio-pc-v3" / "vendor" / "soundtouch"
                pc_page.route(
                    "**/vendor/soundtouch/*",
                    lambda route: route.fulfill(path=str(pc_vendor / route.request.url.rsplit("/", 1)[-1])),
                )
                pc_page.on("pageerror", lambda error: errors.append(str(error)))
                pc_response = pc_page.goto(
                    f"http://127.0.0.1:{server.server_port}/stagemix-ai-studio-pc-v3/",
                    wait_until="load",
                )
                assert pc_response and pc_response.status == 200
                # Grant WebKit a real user activation before exercising HTMLMediaElement.play().
                pc_page.locator("#keyChoose").click()
                pc_page.locator("#pcKeyClose").click()
                # Exercise two PC section Count-ins at the same source positions as the
                # user's reported 10.4s and 21.2s stops, using 156 -> 78 BPM.
                pc_count_wav = bytearray()
                for sample_index in range(RATE * 24):
                    sample = int(1800 * math.sin(2 * math.pi * 440 * sample_index / RATE))
                    pc_count_wav.extend(struct.pack("<hh", sample, sample))
                pc_count_data = (
                    b"RIFF" + struct.pack("<I", 36 + len(pc_count_wav)) + b"WAVE"
                    + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 2, RATE, RATE * 4, 4, 16)
                    + b"data" + struct.pack("<I", len(pc_count_wav)) + bytes(pc_count_wav)
                )
                pc_page.route(
                    "**/pc-countin.wav",
                    lambda route: route.fulfill(body=pc_count_data, content_type="audio/wav"),
                )
                section_count_result = pc_page.evaluate("""async (dataUrl) => {
                    const names = ["vocals", "drums", "bass", "other"];
                    for (const name of names) {
                        const audio = document.createElement("audio");
                        audio.id = "preview_" + name;
                        audio.preload = "auto";
                        audio.src = dataUrl;
                        document.body.appendChild(audio);
                        audio.load();
                    }
                    await Promise.all(names.map(name => new Promise((resolve, reject) => {
                        const audio = document.getElementById("preview_" + name);
                        if (audio.readyState >= 3) return resolve();
                        audio.addEventListener("canplay", resolve, {once:true});
                        audio.addEventListener("error", () => reject(new Error("Synthetic stem failed to load: " + name)), {once:true});
                    })));
                    previewContext = new AudioContext();
                    clickBus = previewContext.createGain();
                    clickBus.connect(previewContext.destination);
                    await previewContext.resume();
                    const period = 60 / 156;
                    const beatTimes = Array.from({length:80}, (_,i) => .39 + i * period);
                    analysis = {meter:4, beatTimes, downbeatOffset:.39};
                    $("playBpm").value = "78";
                    $("baseBpm").value = "156";
                    $("meter").value = "4";
                    const fakeClock = {currentTime:0};
                    const scheduled = [];
                    const engine = new StageMixMetronomeEngine({
                        context:fakeClock,
                        scheduleClick:(when,beat,volume,kind) => scheduled.push({when,beat,volume,kind})
                    });
                    engine.configure({
                        bpm:78,meter:4,rate:.5,anchorSongTime:0,gridAnchorSongTime:.39,anchorContextTime:0,
                        sections:[
                            {id:"verse",startBeat:26,countInBars:2},
                            {id:"chorus",startBeat:54,countInBars:2}
                        ],
                        clickEnabled:false,clickVolume:.2,countVolume:.7
                    });
                    engine.running = true;
                    fakeClock.currentTime = beatTimes[18] / .5 - .1;
                    engine.tick();
                    fakeClock.currentTime = beatTimes[46] / .5 - .1;
                    engine.tick();
                    engine.stop();
                    const sectionClicks = scheduled.filter(event => event.kind === "section-count-in");
                    return {
                        clickTimes:sectionClicks.map(event => event.when),
                        beats:sectionClicks.map(event => event.beat),
                        kinds:sectionClicks.map(event => event.kind),
                        volumes:sectionClicks.map(event => event.volume)
                    };
                }""", "/pc-countin.wav")
                print("PC METRONOME ENGINE WEBKIT (78 BPM, section markers 10.4s + 21.2s):", section_count_result)
                assert len(section_count_result["clickTimes"]) == 16, section_count_result
                intervals = [section_count_result["clickTimes"][i+1]-section_count_result["clickTimes"][i] for i in range(7)] + [section_count_result["clickTimes"][i+1]-section_count_result["clickTimes"][i] for i in range(8,15)]
                assert all(abs(value - 60/78) < .02 for value in intervals), section_count_result
                assert section_count_result["beats"] == [0,1,2,3,0,1,2,3] * 2, section_count_result
                assert section_count_result["volumes"] == [.7] * 16, section_count_result
                # Verify the opening two-bar Count-in uses the same 78 BPM metronome
                # and hands off to the four stems on the next beat, without a timing gap.
                opening_count_result = pc_page.evaluate("""async () => {
                    const names = ["vocals", "drums", "bass", "other"];
                    const originalSoundTouchRegistration = soundTouchRegistration;
                    soundTouchRegistration = window.StageMixSoundTouchNode.register(previewContext,"/vendor/soundtouch/soundtouch-processor.js");
                    await soundTouchRegistration;
                    names.forEach(name => { previewNodes[name] = previewContext.createGain(); });
                    $("playBpm").value = "78";
                    $("baseBpm").value = "78";
                    $("meter").value = "4";
                    $("bars").value = "2";
                    $("countOn").checked = true;
                    $("startVoiceOn").checked = false;
                    $("clickOn").checked = true;
                    ready = true;
                    songStartSeconds = 0;
                    masterPlaying = false;
                    window.__pcOpeningSourceTimes = [];
                    window.__pcOpeningClickTimes = [];
                    window.__pcOpeningStart = previewContext.currentTime;
                    const originalSourceStart = AudioBufferSourceNode.prototype.start;
                    const originalOscillatorStart = OscillatorNode.prototype.start;
                    AudioBufferSourceNode.prototype.start = function(when,offset) {
                        if (this.context === previewContext && this.buffer && Object.values(masterBuffers).includes(this.buffer)) window.__pcOpeningSourceTimes.push({when,offset});
                        return arguments.length > 1 ? originalSourceStart.call(this, when, offset) : originalSourceStart.call(this, when);
                    };
                    OscillatorNode.prototype.start = function(when) {
                        window.__pcOpeningClickTimes.push({when,kind:this._stageMixKind});
                        return originalOscillatorStart.call(this, when);
                    };
                    try {
                        await masterPlay();
                        await new Promise(resolve => setTimeout(resolve, 6700));
                    } finally {
                        AudioBufferSourceNode.prototype.start = originalSourceStart;
                        OscillatorNode.prototype.start = originalOscillatorStart;
                    }
                    const countTimes = window.__pcOpeningClickTimes.filter(event => event.kind === "count-in").map(event => event.when);
                    const normalTimes = window.__pcOpeningClickTimes.filter(event => event.kind === "click").map(event => event.when);
                    const intervals = countTimes.slice(1).map((time,i) => time-countTimes[i]);
                    const result = {
                        clickTimes:countTimes,
                        intervals,
                        normalTimes,
                        sourceTimes:window.__pcOpeningSourceTimes,
                        handoff:window.__pcOpeningSourceTimes[0].when+soundTouchLatencySeconds-countTimes[countTimes.length-1],
                        beatAlignment:normalTimes[0]-(window.__pcOpeningSourceTimes[0].when+soundTouchLatencySeconds),
                        firstBeatGap:normalTimes[0]-countTimes[countTimes.length-1],
                        playing:masterPlaying,
                        status:document.querySelector("#transportStatus").textContent
                    };
                    masterStop();
                    names.forEach(name => {
                        document.getElementById("preview_" + name)?.remove();
                        delete previewNodes[name];
                        delete previewSources[name];
                        delete pitchNodes[name];
                    });
                    const oldContext = previewContext;
                    try { if (oldContext && oldContext.state !== "closed") await oldContext.close(); } catch {}
                    previewContext = null;
                    clickBus = null;
                    masterBus = null;
                    masterBuffers = {};
                    soundTouchLatencySeconds = null;
                    soundTouchRegistration = originalSoundTouchRegistration;
                    // Restore the real PC transport fixture defaults for the following
                    // 4-stem AudioWorklet test.
                    $("baseBpm").value = "120";
                    $("playBpm").value = "120";
                    $("bars").value = "1";
                    $("meter").value = "4";
                    $("countOn").checked = false;
                    $("clickOn").checked = false;
                    updateTempoBounds();
                    return result;
                }""")
                print("PC OPENING COUNT-IN WEBKIT (78 BPM, 2 bars):", opening_count_result)
                assert len(opening_count_result["clickTimes"]) == 8, opening_count_result
                assert all(abs(value - 60/78) < .04 for value in opening_count_result["intervals"]), opening_count_result
                assert len(opening_count_result["sourceTimes"]) == 4, opening_count_result
                assert abs(opening_count_result["beatAlignment"] - .39) < .06, opening_count_result
                assert len(opening_count_result["normalTimes"]) >= 1, opening_count_result
                assert abs(opening_count_result["firstBeatGap"] - 60/78) < .05, opening_count_result
                assert opening_count_result["playing"], opening_count_result
                # The synthetic audio elements and AudioContext were removed above.
                # With a known source key, choosing a target key must calculate and apply
                # the actual semitone shift, not merely change the displayed label.
                pc_page.locator("#keyChoose").click()
                pc_page.locator("#pcKeyOptions button").filter(has_text="C Major").click()
                assert pc_page.locator("#pcKeyDialog").evaluate("(dialog) => dialog.open")
                assert pc_page.locator("#baseKey").input_value() == "C major"
                pc_page.locator("#pcKeyOptions button").filter(has_text="D Major").click()
                target_key_state = pc_page.evaluate("""() => ({
                    source: $("baseKey").value,
                    transpose: transposeSemitones,
                    label: $("songKeyInline").textContent,
                    studioTitle: $("studioSongKeyTitle").textContent
                })""")
                assert target_key_state == {
                    "source": "C major",
                    "transpose": 2,
                    "label": "Key: D major",
                    "studioTitle": "เพลงใหม่ — Key: D major",
                }, target_key_state
                pc_page.locator("#keyReset").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: C major"
                pc_page.locator("#keyChoose").click()
                pc_page.locator("#pcKeyClear").click()
                pc_page.locator("#keyChoose").click()
                pc_page.locator("#pcKeyOptions button").filter(has_text="F# Major").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: F# major"
                pc_page.locator("#pcKeyClose").click()
                pc_page.locator("#keyUp").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: G major"
                pc_page.locator("#keyReset").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: F# major"
                pc_page.locator("#keyDown").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: F major"
                pc_page.locator("#keyReset").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: F# major"

                # Beat 1 micro-adjustment must update the actual Beat Grid used by Click/Count-in.
                pc_page.evaluate("""() => {
                    analysis = {duration: 10, downbeatOffset: .50, firstBeatTime: .50,
                        beatTimes: [.50, 1, 1.50, 2, 2.50, 3, 3.50, 4]};
                    sections = [];
                    $("beatOffset").value = "0.50";
                }""")
                pc_page.locator("#beatOffsetUp").click()
                beat_offset_state = pc_page.evaluate("""() => ({
                    value: $("beatOffset").value,
                    firstBeat: analysis.beatTimes[0],
                    downbeat: analysis.downbeatOffset
                })""")
                assert beat_offset_state == {"value": "0.51", "firstBeat": 0.51, "downbeat": 0.51}, beat_offset_state
                pc_page.evaluate("() => { analysis = null; sections = []; }")
                # Song Start is independent of Beat 1 and can be set from the AI onset suggestion.
                pc_page.evaluate("""() => {
                    analysis = {duration: 12, suggestedSongStartSeconds: 2.25,
                        downbeatOffset: .50, firstBeatTime: .50, beatTimes: [.50, 1, 1.50, 2, 2.50, 3]};
                    setSongStartSeconds(2.25, false);
                    $("useSuggestedStart").disabled = false;
                }""")
                assert pc_page.locator("#songStartInput").input_value() == "2.25"
                pc_page.evaluate("() => { ensureTimeline(); renderTimeline(); }")
                assert pc_page.locator("#songStartMarker").count() == 1
                pc_page.locator("#useSuggestedStart").click()
                start_state = pc_page.evaluate("() => ({start: songStartSeconds, beat1: analysis.beatTimes[0]})")
                assert start_state == {"start": 2.25, "beat1": .50}, start_state
                pc_page.evaluate("() => { analysis = null; sections = []; setSongStartSeconds(0, false); }")

                # Exercise the actual PC 4-track transport, SoundTouch tempo path,
                # and audible Click / Count-in schedulers using short synthetic WAVs.
                pc_wav_path = Path(td) / "pc-preview.wav"
                with wave.open(str(pc_wav_path), "wb") as out:
                    out.setnchannels(2)
                    out.setsampwidth(2)
                    out.setframerate(RATE)
                    tone = bytearray()
                    for sample_index in range(RATE):
                        sample = int(7000 * math.sin(2 * math.pi * 440 * sample_index / RATE))
                        tone.extend(struct.pack("<hh", sample, sample))
                    tone_bytes = bytes(tone)
                    for _ in range(60):
                        out.writeframesraw(tone_bytes)
                pc_wav_bytes = pc_wav_path.read_bytes()
                def fulfill_pc_audio(route):
                    range_header = route.request.headers.get("range")
                    if range_header:
                        bounds = range_header.removeprefix("bytes=").split("-", 1)
                        start = int(bounds[0]) if bounds[0] else 0
                        end = int(bounds[1]) if len(bounds) > 1 and bounds[1] else len(pc_wav_bytes) - 1
                        if not bounds[0] and len(bounds) > 1 and bounds[1]:
                            start = max(0, len(pc_wav_bytes) - int(bounds[1]))
                            end = len(pc_wav_bytes) - 1
                        end = min(end, len(pc_wav_bytes) - 1)
                        body = pc_wav_bytes[start:end + 1]
                        route.fulfill(
                            status=206,
                            headers={
                                "Accept-Ranges": "bytes",
                                "Content-Range": f"bytes {start}-{end}/{len(pc_wav_bytes)}",
                                "Content-Length": str(len(body)),
                                "Content-Type": "audio/wav",
                            },
                            body=body,
                        )
                    else:
                        route.fulfill(
                            status=200,
                            headers={"Accept-Ranges": "bytes", "Content-Type": "audio/wav"},
                            body=pc_wav_bytes,
                        )

                pc_page.route("**/api/jobs/null/stem/*", fulfill_pc_audio)
                pc_page.evaluate("""() => {
                    ready = true;
                    const infos = Object.fromEntries(
                        ["vocals", "drums", "bass", "other"].map(id => [
                            id, {duration: 60, channels: 2, sampleRate: 44100}
                        ])
                    );
                    renderStems({infos});
                    $("startVoiceOn").checked = false;
                    // This test explicitly exercises Count-in; production defaults are intentionally OFF.
                    $("countOn").checked = true;
                }""")
                pc_page.wait_for_function(
                    "() => [...document.querySelectorAll('#stems audio')].length === 4 "
                    "&& [...document.querySelectorAll('#stems audio')].every(a => a.readyState >= 1 && a.duration === 60)",
                    timeout=15000,
                )
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('Count-in 1 ห้อง')",
                    timeout=10000,
                )
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('กำลังเล่น 4 Stem พร้อมกัน')",
                    timeout=10000,
                )
                # Change PC key while all four real stem processors are connected.
                pc_page.wait_for_function("() => masterPitchNodes.length === 4", timeout=10000)
                pc_page.evaluate("""() => {
                    window.__pcPitchParamWrites = [];
                    window.__pcOriginalSetTargetAtTime = AudioParam.prototype.setTargetAtTime;
                    AudioParam.prototype.setTargetAtTime = function(value, time, constant) {
                        window.__pcPitchParamWrites.push(value);
                        return window.__pcOriginalSetTargetAtTime.call(this, value, time, constant);
                    };
                }""")
                pc_page.locator("#keyUp").click()
                pc_pitch_writes = pc_page.evaluate("() => window.__pcPitchParamWrites")
                assert pc_pitch_writes.count(1) >= 4, pc_pitch_writes
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: G major"
                pc_page.locator("#keyReset").click()
                assert pc_page.locator("#songKeyInline").inner_text() == "Key: F# major"
                pc_page.evaluate("() => { AudioParam.prototype.setTargetAtTime = window.__pcOriginalSetTargetAtTime; }")

                # Measure the actual PC AudioContext master transport and tempo output,
                # not the now-paused HTML media preview elements.
                pc_page.wait_for_function(
                    "() => masterPlaying && masterPitchNodes.length===4 && masterPlaybackSources.length===4 && getMasterPosition()>2",
                    timeout=10000,
                )
                pc_page.wait_for_timeout(1000)
                pc_page.evaluate("""() => {
                    window.__pcTempoParamWrites = [];
                    window.__pcOriginalTempoSetTarget = AudioParam.prototype.setTargetAtTime;
                    AudioParam.prototype.setTargetAtTime = function(value, time, constant) {
                        window.__pcTempoParamWrites.push(value);
                        return window.__pcOriginalTempoSetTarget.call(this, value, time, constant);
                    };
                }""")
                pc_page.locator("#playBpm").fill("132")
                pc_page.locator("#playBpm").dispatch_event("change")
                pc_faster = pc_page.evaluate("""async () => {
                    const analyser=previewContext.createAnalyser();analyser.fftSize=32768;masterBus.connect(analyser);analyser.connect(previewContext.destination);
                    await new Promise(resolve=>setTimeout(resolve,1500));
                    const bins=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(bins);
                    let peak=-Infinity,index=0;for(let i=1;i<bins.length;i++)if(bins[i]>peak){peak=bins[i];index=i}
                    analyser.disconnect();
                    return {transportRate:masterTransportRate,tempoWrites:window.__pcTempoParamWrites,frequency:index*previewContext.sampleRate/analyser.fftSize,peakDb:peak};
                }""")
                print("PC +10% TEMPO MEASUREMENT:", pc_faster)
                assert abs(pc_faster["transportRate"]-1.1)<.01, pc_faster
                assert pc_faster["tempoWrites"].count(1.1) >= 8, pc_faster
                assert abs(pc_faster["frequency"]-440)/440<.04, pc_faster

                pc_page.evaluate("() => { window.__pcTempoParamWrites = []; }")
                pc_page.locator("#playBpm").fill("108")
                pc_page.locator("#playBpm").dispatch_event("change")
                pc_page.locator("#masterSeek").evaluate("""el => {
                    el.value = "5000";
                    el.dispatchEvent(new Event("input",{bubbles:true}));
                    el.dispatchEvent(new Event("change",{bubbles:true}));
                }""")
                pc_page.wait_for_function(
                    "() => masterPlaying && masterPitchNodes.length===4 && masterPlaybackSources.length===4 && getMasterPosition()>=5",
                    timeout=10000,
                )
                pc_page.wait_for_timeout(1000)
                pc_slower = pc_page.evaluate("""async () => ({
                    transportRate:masterTransportRate,
                    tempoWrites:window.__pcTempoParamWrites,
                    songPosition:getMasterPosition()
                })""")
                print("PC -10% TEMPO MEASUREMENT:", pc_slower)
                assert abs(pc_slower["transportRate"]-.9)<.01, pc_slower
                assert pc_slower["tempoWrites"].count(.9) >= 8, pc_slower
                assert pc_slower["songPosition"] >= 5, pc_slower
                pc_page.evaluate("() => { AudioParam.prototype.setTargetAtTime = window.__pcOriginalTempoSetTarget; }")

                # Verify audible frequency through the real SoundTouch AudioWorklet,
                # rather than trusting only the selected semitone value or nonzero RMS.
                # Standalone sine-wave DSP check below exercises the processor directly;
                # the UI's current selected key is intentionally independent of this fixture.
                pitch_measurements = pc_page.evaluate("""async () => {
                    const ctx = new AudioContext();
                    await ctx.audioWorklet.addModule('/vendor/soundtouch/soundtouch-processor.js');
                    const measure = async (semitones) => {
                        const oscillator = ctx.createOscillator();
                        oscillator.type = 'sine';
                        oscillator.frequency.value = 440;
                        const node = new AudioWorkletNode(ctx, 'soundtouch-processor', {
                            numberOfInputs: 1,
                            numberOfOutputs: 1,
                            outputChannelCount: [2],
                            processorOptions: {
                                stretchParameters: {sequenceMs: 80, seekWindowMs: 20, overlapMs: 8}
                            }
                        });
                        const analyser = ctx.createAnalyser();
                        analyser.fftSize = 32768;
                        node.parameters.get('pitchSemitones').setValueAtTime(semitones, ctx.currentTime);
                        node.parameters.get('playbackRate').setValueAtTime(1, ctx.currentTime);
                        oscillator.connect(node);
                        node.connect(analyser);
                        analyser.connect(ctx.destination);
                        await ctx.resume();
                        oscillator.start();
                        await new Promise(resolve => setTimeout(resolve, 1800));
                        const spectrum = new Float32Array(analyser.frequencyBinCount);
                        analyser.getFloatFrequencyData(spectrum);
                        let peak = -Infinity, peakBin = 0;
                        for (let i = 1; i < spectrum.length; i++) {
                            if (spectrum[i] > peak) { peak = spectrum[i]; peakBin = i; }
                        }
                        oscillator.stop();
                        node.disconnect(); analyser.disconnect();
                        return {semitones, frequency: peakBin * ctx.sampleRate / analyser.fftSize, peakDb: peak};
                    };
                    const result = [];
                    for (const shift of [0, 2, -2]) result.push(await measure(shift));
                    await ctx.close();
                    return result;
                }""")
                print("SOUNDTOUCH PITCH FREQUENCY:", pitch_measurements)
                expected_pitch = {0: 440, 2: 440 * (2 ** (2 / 12)), -2: 440 * (2 ** (-2 / 12))}
                for measured in pitch_measurements:
                    expected = expected_pitch[measured["semitones"]]
                    assert abs(measured["frequency"] - expected) / expected < 0.04, {
                        "measured": measured, "expectedHz": expected
                    }

                # A tiny nonzero media clock at the beginning must still trigger Count-in
                # and normalize the four stems to the same true song start.
                pc_page.locator("#masterPause").click()
                pc_page.evaluate("""() => {
                    masterPausedSongTime = 0.02;
                    document.querySelectorAll("#stems audio").forEach(audio => { audio.currentTime = 0.02; });
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('Count-in 1 ห้อง')",
                    timeout=10000,
                )
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('กำลังเล่น 4 Stem พร้อมกัน')",
                    timeout=10000,
                )
                pc_page.locator("#masterPause").click()
                # A non-zero Song Start is applied identically to all four stems;
                # the spoken cue must complete before the first Count-in click.
                pc_page.evaluate("""() => {
                    masterStop(); setSongStartSeconds(2.5, false); $("startVoiceOn").checked = true;
                    $("countOn").checked = true; window.__preRollOrder = [];
                    window.__originalFireForPreRoll = fireMasterClick;
                    window.__originalSpeakForPreRoll = speakStartCue;
                    fireMasterClick = (when, beat) => window.__preRollOrder.push("click:" + beat);
                    speakStartCue = async () => { window.__preRollOrder.push("START"); };
                    getMasterAudio().forEach(audio => { audio.currentTime = 0; });
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function("() => document.querySelector('#transportStatus').textContent.includes('Count-in 1 ห้อง')", timeout=10000)
                pre_roll_order = pc_page.evaluate("() => window.__preRollOrder")
                assert pre_roll_order and pre_roll_order[0] == "START", pre_roll_order
                pc_page.wait_for_function("() => document.querySelector('#transportStatus').textContent.includes('กำลังเล่น 4 Stem พร้อมกัน')", timeout=10000)
                aligned_starts = pc_page.evaluate("() => getMasterAudio().map(audio => audio.currentTime)")
                assert min(aligned_starts) >= 2.5, aligned_starts
                assert max(aligned_starts) - min(aligned_starts) < .15, aligned_starts
                pc_page.locator("#masterPause").click()
                pc_page.evaluate("""() => {
                    fireMasterClick = window.__originalFireForPreRoll;
                    speakStartCue = window.__originalSpeakForPreRoll;
                    setSongStartSeconds(0, false); getMasterAudio().forEach(audio => { audio.currentTime = 0; });
                }""")

                # The first beat at t=0 must not be skipped just because media.currentTime
                # has advanced by 50 ms while the media starts.
                pc_page.evaluate("""() => {
                    masterPause();
                    $("clickOn").checked = true;
                    analysis = {duration: 12, bpm: 120, beatTimes: [0, .5, 1, 1.5, 2, 2.5]};
                    document.querySelectorAll("#stems audio").forEach(audio => { audio.currentTime = .05; });
                    window.__scheduledClickBeats = [];
                    window.__originalFireMasterClick = fireMasterClick;
                    fireMasterClick = (when, beat) => window.__scheduledClickBeats.push({when, beat});
                    masterPlaying = true;
                    startMetronomeTransport(getMasterAudio()[0]?.currentTime||0);
                }""")
                pc_page.wait_for_function(
                    "() => window.__scheduledClickBeats && window.__scheduledClickBeats.length > 0",
                    timeout=3000,
                )
                first_click = pc_page.evaluate("() => window.__scheduledClickBeats[0]")
                assert first_click["beat"] == 0, first_click
                pc_page.evaluate("""() => {
                    masterPause();
                    fireMasterClick = window.__originalFireMasterClick;
                    analysis = null;
                }""")
                pc_page.evaluate("""() => {
                    window.__pcTempoApplied = null;
                    const original = applyPCPlaybackRate;
                    applyPCPlaybackRate = () => {
                        original();
                        window.__pcTempoApplied = masterRate();
                    };
                }""")
                pc_page.locator("#playBpm").fill("132")
                pc_page.locator("#playBpm").dispatch_event("change")
                tempo_state = pc_page.evaluate("""() => ({
                    sourceRate: document.querySelector('#preview_vocals').playbackRate,
                    workletRate: window.__pcTempoApplied,
                    status: document.querySelector('#studioTempo').textContent
                })""")
                assert abs(tempo_state["sourceRate"] - 1.1) < 0.01, tempo_state
                assert abs(tempo_state["workletRate"] - 1.1) < 0.01, tempo_state
                assert tempo_state["status"] == "132 BPM", tempo_state
                pc_page.locator("#tempoUp").click()
                assert pc_page.locator("#playBpm").input_value() == "133"
                pc_page.locator("#tempoDown").click()
                assert pc_page.locator("#playBpm").input_value() == "132"
                pc_page.locator("#testClick").click()
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('ทดสอบเสร็จแล้ว')",
                    timeout=10000,
                )
                pc_page.locator("#testCountIn").click()
                pc_page.wait_for_function(
                    "() => document.querySelector('#transportStatus').textContent.includes('ทดสอบเสร็จแล้ว')",
                    timeout=10000,
                )
                pc_page.locator("#masterStop").click()
                pc_page.wait_for_function("() => masterCueNodes.length === 0", timeout=3000)

                # Verify the PC Click scheduler follows the actual tempo-scaled beat
                # timeline, then re-anchors cleanly when BPM changes during playback.
                pc_page.evaluate("""() => {
                    analysis = {
                        duration: 220, bpm: 120, meter: 4, firstBeatTime: 0, downbeatOffset: 0,
                        beatTimes: Array.from({length: 440}, (_, i) => i * .5)
                    };
                    $("baseBpm").value = "120";
                    $("playBpm").value = "132";
                    $("countOn").checked = false;
                    $("clickOn").checked = true;
                    getMasterAudio().forEach(audio => { audio.currentTime = 2; });
                    window.__pcClickSchedule = [];
                    window.__pcOriginalFireForTempoTest = fireMasterClick;
                    fireMasterClick = (when, beat) => window.__pcClickSchedule.push({when, beat});
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function("() => window.__pcClickSchedule.length >= 5", timeout=7000)
                faster_clicks = pc_page.evaluate("""() => window.__pcClickSchedule.map(x => x.when)""")
                faster_click_intervals = [b - a for a, b in zip(faster_clicks, faster_clicks[1:])]
                assert all(abs(value - 60 / 132) < .07 for value in faster_click_intervals[1:3]), faster_click_intervals

                pc_page.evaluate("""() => {
                    window.__pcClickSchedule = [];
                    $("playBpm").value = "108";
                    commitTempoChange();
                }""")
                pc_page.wait_for_function("() => window.__pcClickSchedule.length >= 4", timeout=7000)
                slower_clicks = pc_page.evaluate("""() => window.__pcClickSchedule.map(x => x.when)""")
                slower_click_intervals = [b - a for a, b in zip(slower_clicks, slower_clicks[1:])]
                assert all(abs(value - 60 / 108) < .08 for value in slower_click_intervals[1:3]), slower_click_intervals
                pc_page.evaluate("""() => {
                    masterPause();
                    fireMasterClick = window.__pcOriginalFireForTempoTest;
                    analysis = null;
                }""")

                # Selecting a detected half-time alternative must update the source BPM,
                # playback BPM and Beat Grid together before exporting to iPad.
                pc_page.evaluate("""() => {
                    analysis = {
                        duration: 60, bpm: 156.6, meter: 4, firstBeatTime: .2, downbeatOffset: .2,
                        beatTimes: Array.from({length: 156}, (_, i) => .2 + i * 60 / 156.6 + (i % 3 === 0 ? .018 : i % 3 === 1 ? -.012 : 0)),
                        tempoHalfCandidateBpm: 78.0,
                        tempoHalfCandidateOffset: .295
                    };
                    sections = [];
                    $("baseBpm").value = "156.6";
                    $("playBpm").value = "156.6";
                    updateTempoCandidateButton();
                }""")
                assert "78.00" in pc_page.locator("#useTempoCandidate").inner_text()
                pc_page.locator("#useTempoCandidate").click()
                candidate_tempo = pc_page.evaluate("""() => ({
                    base: Number($("baseBpm").value),
                    play: Number($("playBpm").value),
                    analysis: analysis.bpm,
                    beatInterval: analysis.beatTimes[1] - analysis.beatTimes[0],
                    firstBeatTime: analysis.firstBeatTime,
                    downbeatOffset: analysis.downbeatOffset,
                    beatOffsetControl: $("beatOffset").value,
                    beatCount: analysis.beatTimes.length,
                    playbackRate: $("preview_vocals").playbackRate
                })""")
                assert abs(candidate_tempo["base"] - 78.0) < .01, candidate_tempo
                assert abs(candidate_tempo["play"] - 78.0) < .01, candidate_tempo
                assert abs(candidate_tempo["analysis"] - 78.0) < .01, candidate_tempo
                assert abs(candidate_tempo["beatInterval"] - 60 / 78.0) < .001, candidate_tempo
                assert abs(candidate_tempo["firstBeatTime"] - .295) < .0001, candidate_tempo
                assert abs(candidate_tempo["downbeatOffset"] - .295) < .0001, candidate_tempo
                assert abs(float(candidate_tempo["beatOffsetControl"]) - .29) < .001, candidate_tempo
                assert candidate_tempo["beatCount"] >= 75, candidate_tempo
                assert abs(candidate_tempo["playbackRate"] - 1) < .01, candidate_tempo

                # Play the phase-refined 78 BPM grid through the real PC transport.
                # The click scheduler must follow its 0.769 s pulse without drifting
                # back to the old 156 BPM subdivision or freezing the four stems.
                pc_page.evaluate("""() => {
                    $("clickOn").checked = true;
                    $("countOn").checked = false;
                    songStartSeconds = analysis.beatTimes[3];
                    getMasterAudio().forEach(a => { a.pause(); a.currentTime = songStartSeconds; });
                    window.__pcHalfTimeClickTimes = [];
                    window.__pcHalfTimeOriginalFire = fireMasterClick;
                    fireMasterClick = (when, beat) => window.__pcHalfTimeClickTimes.push({when, beat, contextNow: previewContext.currentTime, audioNow: getMasterAudio()[0].currentTime});
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function("() => window.__pcHalfTimeClickTimes.length >= 6", timeout=8000)
                half_time_clicks = pc_page.evaluate("() => window.__pcHalfTimeClickTimes.map(x => x.when)")
                first_click_delay = pc_page.evaluate("() => window.__pcHalfTimeClickTimes[0].when - window.__pcHalfTimeClickTimes[0].contextNow")
                first_click_audio_time = pc_page.evaluate("() => window.__pcHalfTimeClickTimes[0].audioNow")
                grid_anchor = candidate_tempo["downbeatOffset"]
                grid_period = 60 / 78.0
                grid_position = (first_click_audio_time - grid_anchor) / grid_period
                nearest_grid_beat = round(grid_position)
                if abs(grid_anchor + nearest_grid_beat * grid_period - first_click_audio_time) <= .06:
                    expected_grid_beat = max(0, nearest_grid_beat)
                else:
                    expected_grid_beat = max(0, math.ceil(grid_position - 1e-7))
                expected_grid_time = grid_anchor + expected_grid_beat * grid_period
                expected_first_click_delay = max(.005, expected_grid_time - first_click_audio_time)
                assert 0 <= first_click_delay <= .35, first_click_delay
                assert abs(first_click_delay - expected_first_click_delay) < .03, (first_click_delay, expected_first_click_delay)
                assert abs(first_click_audio_time + first_click_delay - expected_grid_time) < .03, (first_click_audio_time, first_click_delay, expected_grid_time)
                half_time_click_intervals = [b - a for a, b in zip(half_time_clicks, half_time_clicks[1:])]
                assert all(abs(value - 60 / 78.0) < .07 for value in half_time_click_intervals[1:5]), half_time_click_intervals
                assert pc_page.evaluate("() => masterPlaying && getMasterAudio().every(a => !a.paused)"), "four stems must keep playing while the half-time click is active"
                pc_page.locator("#masterPause").click()
                pc_page.evaluate("() => { fireMasterClick = window.__pcHalfTimeOriginalFire; }")

                # 30-second real-audio soak: keep all four stems playing while the
                # production oscillator Click scheduler runs at the corrected 78 BPM.
                # Capture actual Web Audio oscillator start times and compare them to
                # the source Beat Grid, then verify nodes are released on pause.
                pc_page.evaluate("""() => {
                    window.__pcActualClickEvents = [];
                    window.__pcOriginalOscillatorStartForSoak = OscillatorNode.prototype.start;
                    OscillatorNode.prototype.start = function(when) {
                        if (window.__pcCaptureActualClick) {
                            window.__pcActualClickEvents.push({
                                when, contextNow: previewContext.currentTime,
                                audioNow: getMasterAudio()[0].currentTime,
                                beatIndex: this._stageMixBeatIndex
                            });
                        }
                        return window.__pcOriginalOscillatorStartForSoak.call(this, when);
                    };
                    window.__pcCaptureActualClick = true;
                    $("clickOn").checked = true;
                    $("countOn").checked = false;
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_timeout(30000)
                pc_soak = pc_page.evaluate("""() => ({
                    playing: masterPlaying,
                    paused: getMasterAudio().map(a => a.paused),
                    times: window.__pcActualClickEvents.map(x => x.when),
                    events: window.__pcActualClickEvents,
                    pendingNodes: masterCueNodes.length,
                    currentTimes: getMasterAudio().map(a => a.currentTime)
                })""")
                assert pc_soak["playing"] and not any(pc_soak["paused"]), pc_soak
                assert min(pc_soak["currentTimes"]) > 30, pc_soak
                assert len(pc_soak["events"]) >= 30, pc_soak
                soak_intervals = [b - a for a, b in zip(pc_soak["times"], pc_soak["times"][1:])]
                assert all(abs(value - 60 / 78.0) < .07 for value in soak_intervals), soak_intervals
                for event in pc_soak["events"]:
                    beat_time = candidate_tempo["firstBeatTime"] + event["beatIndex"] * 60 / 78.0
                    expected_delay = max(0, beat_time - event["audioNow"])
                    assert abs((event["when"] - event["contextNow"]) - expected_delay) < .07, event
                assert pc_soak["pendingNodes"] <= 2, pc_soak
                pc_page.locator("#masterPause").click()
                pc_page.wait_for_function("() => masterCueNodes.length === 0", timeout=3000)
                pc_page.evaluate("""() => {
                    window.__pcCaptureActualClick = false;
                    OscillatorNode.prototype.start = window.__pcOriginalOscillatorStartForSoak;
                }""")

                # Exercise the central metronome's Section Count-in while all four
                # real media elements keep playing through the 10.5s section boundary.
                pc_page.evaluate("""async () => {
                    masterPause();
                    analysis = {duration: 60, bpm: 120, meter: 4,
                        beatTimes: Array.from({length: 120}, (_, i) => i * .5)};
                    sections = [
                        {id: "intro", label: "Intro", startBeat: 0, startTime: 0, countInBars: 0},
                        {id: "verse", label: "Verse", startBeat: 21, startTime: 10.5, countInBars: 1}
                    ];
                    $("baseBpm").value = "120";
                    $("playBpm").value = "120";
                    $("meter").value = "4";
                    $("clickVol").value = ".2";
                    $("countVol").value = ".7";
                    $("clickOn").checked = true;
                    $("sectionCountOn").checked = true;
                    window.__sectionClickEvents = [];
                    window.__sectionInterruptions = [];
                    window.__sectionOriginalFire = fireMasterClick;
                    fireMasterClick = (when, beat, volume) => window.__sectionClickEvents.push({
                        when, beat, volume, playing: masterPlaying, counting: masterCounting
                    });
                    getMasterAudio().forEach(a => {
                        a.pause(); a.currentTime = 8; a.playbackRate = 1;
                    });
                    await Promise.all(getMasterAudio().map(a => a.play()));
                    await new Promise(resolve => setTimeout(resolve, 120));
                    getMasterAudio().forEach(a => {
                        a.addEventListener("pause", () => {
                            if (masterPlaying) window.__sectionInterruptions.push({type:"pause",time:a.currentTime});
                        });
                        a.addEventListener("seeking", () => {
                            if (masterPlaying) window.__sectionInterruptions.push({type:"seeking",time:a.currentTime});
                        });
                    });
                    masterPlaying = true;
                    masterCounting = false;
                    startMetronomeTransport(getMasterAudio()[0]?.currentTime||8);
                }""")
                pc_page.wait_for_function(
                    "() => getMasterAudio().length === 4 && getMasterAudio().every(a => !a.paused && a.currentTime >= 10.55) && window.__sectionClickEvents.filter(event => event.volume === .7).length >= 4",
                    timeout=12000,
                )
                section_resume = pc_page.evaluate("""() => ({
                    playing: masterPlaying,
                    paused: getMasterAudio().map(a => a.paused),
                    times: getMasterAudio().map(a => a.currentTime),
                    interruptions: window.__sectionInterruptions,
                    clicks: window.__sectionClickEvents.filter(event => event.volume === .7)
                })""")
                assert section_resume["playing"] and not any(section_resume["paused"]), section_resume
                assert min(section_resume["times"]) >= 10.5 and max(section_resume["times"]) - min(section_resume["times"]) < .15, section_resume
                assert not section_resume["interruptions"], section_resume
                assert len(section_resume["clicks"]) == 4, section_resume
                assert [event["beat"] for event in section_resume["clicks"]] == [0, 1, 2, 3], section_resume
                assert all(event["playing"] and not event["counting"] for event in section_resume["clicks"]), section_resume
                pc_page.evaluate("() => masterPause()")
                pc_page.evaluate("() => { fireMasterClick = window.__sectionOriginalFire; }")
                
                # Regression: crossing a section marker during ordinary playback
                # must not pause or seek the stems when both Click and Section Count-in
                # are disabled. This mirrors the user's reported ~10s interruption.
                pc_page.evaluate("""() => {
                    masterPause();
                    $("clickOn").checked = false;
                    $("countOn").checked = false;
                    $("sectionCountOn").checked = false;
                    window.__plainPlaybackInterruptions = [];
                    getMasterAudio().forEach(a => {
                        a.pause();
                        a.currentTime = 9.4;
                        a.playbackRate = 1;
                    });
                }""")
                pc_page.locator("#masterPlay").click()
                pc_page.wait_for_function("() => masterPlaying && getMasterAudio().length === 4 && getMasterAudio().every(a => !a.paused)", timeout=10000)
                pc_page.wait_for_timeout(120)
                pc_page.evaluate("""() => {
                    getMasterAudio().forEach(a => {
                        a.addEventListener("pause", () => {
                            if (masterPlaying) window.__plainPlaybackInterruptions.push({type:"pause", time:a.currentTime});
                        });
                        a.addEventListener("seeking", () => {
                            if (masterPlaying) window.__plainPlaybackInterruptions.push({type:"seeking", time:a.currentTime});
                        });
                    });
                }""")
                pc_page.wait_for_timeout(2500)
                plain_playback = pc_page.evaluate("""() => ({
                    playing: masterPlaying,
                    paused: getMasterAudio().map(a => a.paused),
                    times: getMasterAudio().map(a => a.currentTime),
                    interruptions: window.__plainPlaybackInterruptions
                })""")
                assert plain_playback["playing"] and not any(plain_playback["paused"]), plain_playback
                assert min(plain_playback["times"]) >= 11.7, plain_playback
                assert not plain_playback["interruptions"], plain_playback
                pc_page.locator("#masterPause").click()


                # Correcting the detected source BPM must not invert the playback-rate
                # relationship. If playback was following the old base, it follows the
                # corrected base; an independently selected playback tempo is preserved.
                pc_page.evaluate("""() => {
                    analysis = {
                        duration: 60, bpm: 120, meter: 4, firstBeatTime: 0, downbeatOffset: 0,
                        beatTimes: Array.from({length: 120}, (_, i) => i * .5)
                    };
                    sections = [];
                    $("baseBpm").value = "120";
                    $("playBpm").value = "120";
                    $("correctBpm").value = "60";
                    $("applyBpm").click();
                }""")
                corrected_tempo = pc_page.evaluate("""() => ({
                    base: $("baseBpm").value,
                    play: $("playBpm").value,
                    sourceRate: $("preview_vocals").playbackRate,
                    workletRate: window.__pcTempoApplied
                })""")
                assert corrected_tempo["base"] == "60" and corrected_tempo["play"] == "60", corrected_tempo
                assert abs(corrected_tempo["sourceRate"] - 1) < .01, corrected_tempo
                assert abs(corrected_tempo["workletRate"] - 1) < .01, corrected_tempo

                pc_page.locator("#playBpm").fill("90")
                pc_page.locator("#playBpm").dispatch_event("change")
                pc_page.locator("#correctBpm").fill("70")
                pc_page.locator("#applyBpm").click()
                custom_tempo = pc_page.evaluate("""() => ({
                    base: $("baseBpm").value,
                    play: $("playBpm").value,
                    sourceRate: $("preview_vocals").playbackRate,
                    workletRate: window.__pcTempoApplied
                })""")
                expected_custom_rate = 90 / 70
                assert custom_tempo["base"] == "70" and custom_tempo["play"] == "90", custom_tempo
                assert abs(custom_tempo["sourceRate"] - expected_custom_rate) < .01, custom_tempo
                assert abs(custom_tempo["workletRate"] - expected_custom_rate) < .01, custom_tempo

                # Switching to a second song must clear all first-song state.
                pc_page.evaluate("""() => {
                    $("title").value = "First Song";
                    $("artist").value = "Test Artist";
                    $("baseBpm").value = "128";
                    $("playBpm").value = "140";
                    $("baseKey").value = "F# major";
                    transposeSemitones = 3;
                    analysis = {bpm: 128, beatTimes: [0, .46875]};
                    sections = [{label: "Verse", startBeat: 0}];
                    gains.vocals = 0.4;
                    trackMuted.drums = true;
                    resetForNewTrack("Second Song");
                }""")
                reset_state = pc_page.evaluate("""() => ({
                    title: $("title").value,
                    artist: $("artist").value,
                    baseBpm: $("baseBpm").value,
                    playBpm: $("playBpm").value,
                    key: $("baseKey").value,
                    transpose: transposeSemitones,
                    analysis: analysis,
                    sections: sections,
                    gains: {...gains},
                    muted: {...trackMuted},
                    masterDisabled: $("masterPlay").disabled,
                    exportDisabled: $("export").disabled,
                    stemRows: $("stems").querySelectorAll("audio").length
                })""")
                assert reset_state["title"] == "Second Song", reset_state
                assert reset_state["artist"] == "", reset_state
                assert reset_state["baseBpm"] == "120" and reset_state["playBpm"] == "120", reset_state
                assert reset_state["key"] == "" and reset_state["transpose"] == 0, reset_state
                assert reset_state["analysis"] is None and reset_state["sections"] == [], reset_state
                assert all(value == 1 for value in reset_state["gains"].values()), reset_state
                assert not any(reset_state["muted"].values()), reset_state
                assert reset_state["masterDisabled"] and reset_state["exportDisabled"], reset_state
                assert reset_state["stemRows"] == 0, reset_state
                pc_page.close()

                bpm = page.locator("#bpm")
                assert bpm.input_value() == "120"
                page.wait_for_function("!document.querySelector('#bpmUp').disabled", timeout=5000)
                page.locator("#bpmUp").click()
                assert bpm.input_value() == "121"
                page.locator("#bpmDown").click()
                assert bpm.input_value() == "120"

                page.evaluate("""() => {
                    window.__liveContinuousClickTimes = [];
                    window.__liveOriginalOscillatorStart = OscillatorNode.prototype.start;
                    OscillatorNode.prototype.start = function(when) {
                        window.__liveContinuousClickTimes.push(Number.isFinite(when) ? when : this.context.currentTime);
                        return window.__liveOriginalOscillatorStart.call(this, when);
                    };
                }""")
                page.locator("#play").click()
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('Count In · 1 ห้อง')",
                    timeout=10000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=10000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#runtime').textContent.includes('DSP ready 4/4')",
                    timeout=20000,
                )
                # Change key while all four Live tracks are connected: the selected
                # semitone value must reach every active SoundTouch AudioParam.
                page.evaluate("""() => {
                    window.__livePitchParamWrites = [];
                    const original = AudioParam.prototype.setTargetAtTime;
                    AudioParam.prototype.setTargetAtTime = function(value, time, constant) {
                        window.__livePitchParamWrites.push(value);
                        return original.call(this, value, time, constant);
                    };
                }""")
                page.locator("#liveKeyChoose").click()
                page.locator("#liveKeyOptions button").filter(has_text="D Major").click()
                page.locator("#liveKeyUp").click()
                live_pitch_writes = page.evaluate("() => window.__livePitchParamWrites")
                assert live_pitch_writes.count(2) >= 4 and live_pitch_writes.count(3) >= 4, live_pitch_writes
                live_key_title = page.locator("#songKeyTitle").inner_text()
                assert "Key: Eb major" in live_key_title, live_key_title
                page.locator("#bpmUp").click()
                assert bpm.input_value() == "121"
                page.locator("#bpmDown").click()
                assert bpm.input_value() == "120"
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('Count In ก่อน Verse')",
                    timeout=15000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=10000,
                )
                page.evaluate("() => { window.__liveContinuousClickTimes = []; }")
                page.wait_for_function("() => window.__liveContinuousClickTimes.length >= 2", timeout=3000)
                live_click_times = page.evaluate("() => window.__liveContinuousClickTimes.slice()")
                live_click_intervals = [b - a for a, b in zip(live_click_times, live_click_times[1:])]
                assert all(abs(value - .5) < .07 for value in live_click_intervals[:1]), live_click_intervals
                page.evaluate("() => { document.getElementById('clickOn').checked = false; document.getElementById('clickOn').dispatchEvent(new Event('change')); }")
                live_audio_measurement = page.evaluate("""async () => {
                    const output = window.__liveMasterOutput;
                    if (!output) throw new Error("Live master audio output was not captured");
                    const audioContext = output.context;
                    const analyser = audioContext.createAnalyser();
                    analyser.fftSize = 32768;
                    output.connect(analyser);
                    analyser.connect(audioContext.destination);
                    await new Promise(resolve => setTimeout(resolve, 1800));
                    const spectrum = new Float32Array(analyser.frequencyBinCount);
                    analyser.getFloatFrequencyData(spectrum);
                    let peak = -Infinity, peakBin = 0;
                    for (let i = 1; i < spectrum.length; i++) {
                        if (spectrum[i] > peak) { peak = spectrum[i]; peakBin = i; }
                    }
                    analyser.disconnect();
                    return {frequency: peakBin * audioContext.sampleRate / analyser.fftSize, peakDb: peak};
                }""")
                expected_live_hz = 440 * (2 ** (3 / 12))
                print("LIVE SOUNDTOUCH OUTPUT:", live_audio_measurement)
                assert abs(live_audio_measurement["frequency"] - expected_live_hz) / expected_live_hz < 0.04, {
                    "measured": live_audio_measurement, "expectedHz": expected_live_hz
                }

                # Verify actual tempo direction and pitch preservation at both sides
                # of the source BPM, not only the displayed BPM or AudioParam values.
                for _ in range(3):
                    page.locator("#liveKeyDown").click()
                page.evaluate("() => { document.getElementById('clickOn').checked = true; document.getElementById('clickOn').dispatchEvent(new Event('change')); window.__liveContinuousClickTimes = []; }")
                page.locator("#bpm").fill("132")
                page.locator("#bpm").dispatch_event("change")
                page.wait_for_function(
                    "() => window.__liveAudioElements && window.__liveAudioElements.length === 4 "
                    "&& window.__liveAudioElements.every(a => !a.paused && a.currentTime > 8.5)",
                    timeout=10000,
                )
                page.evaluate("() => { window.__liveContinuousClickTimes = []; }")
                page.wait_for_function("() => window.__liveContinuousClickTimes.length >= 6", timeout=8000)
                faster_live_clicks = page.evaluate("() => window.__liveContinuousClickTimes.slice()")
                faster_live_intervals = [b - a for a, b in zip(faster_live_clicks, faster_live_clicks[1:])]
                assert all(abs(value - 60 / 132) < .07 for value in faster_live_intervals[-2:]), faster_live_intervals
                page.evaluate("() => { document.getElementById('clickOn').checked = false; document.getElementById('clickOn').dispatchEvent(new Event('change')); }")
                # Seek all four stems together beyond the only section marker so the
                # tempo measurement cannot include a section Count-in reposition.
                page.locator("#seek").evaluate("""el => {
                    const audio = window.__liveAudioElements[0];
                    el.value = String(Math.round(10 / audio.duration * 1000));
                    el.dispatchEvent(new Event("input", {bubbles: true}));
                    el.dispatchEvent(new Event("change", {bubbles: true}));
                }""")
                page.wait_for_function(
                    "() => { const a=window.__liveAudioElements; return a && a.length===4 "
                    "&& a.every(x=>!x.paused&&x.currentTime>=10) "
                    "&& Math.max(...a.map(x=>x.currentTime))-Math.min(...a.map(x=>x.currentTime))<.1; }",
                    timeout=15000,
                )
                faster_measurement = page.evaluate("""async () => {
                    const audios = window.__liveAudioElements, audio = audios[0], before = audio.currentTime;
                    const wallStart = window.__liveMasterOutput.context.currentTime;
                    await new Promise(resolve => setTimeout(resolve, 1000));
                    const wallElapsed = window.__liveMasterOutput.context.currentTime - wallStart;
                    const elapsed = audio.currentTime - before;
                    const rates = audios.map(a => a.playbackRate), paused = audios.map(a => a.paused);
                    const pitchPreservation = audios.map(a => ({preservesPitch: a.preservesPitch, webkitPreservesPitch: a.webkitPreservesPitch}));
                    const output = window.__liveMasterOutput, context = output.context;
                    const analyser = context.createAnalyser(); analyser.fftSize = 32768;
                    output.connect(analyser); analyser.connect(context.destination);
                    await new Promise(resolve => setTimeout(resolve, 1200));
                    const bins = new Float32Array(analyser.frequencyBinCount);
                    analyser.getFloatFrequencyData(bins);
                    let peak = -Infinity, index = 0;
                    for (let i = 1; i < bins.length; i++) if (bins[i] > peak) { peak = bins[i]; index = i; }
                    analyser.disconnect();
                    return {elapsed, wallElapsed, ratio: elapsed / wallElapsed, rates, paused, pitchPreservation, keyShift: document.querySelector("#liveKeyShift").textContent, frequency: index * context.sampleRate / analyser.fftSize, peakDb: peak};
                }""")
                print("LIVE +10 BPM MEASUREMENT:", faster_measurement)
                assert 1.03 <= faster_measurement["ratio"] <= 1.17, faster_measurement
                assert all(abs(value - 1.1) < 0.01 for value in faster_measurement["rates"]), faster_measurement
                assert not any(faster_measurement["paused"]), faster_measurement
                assert abs(faster_measurement["frequency"] - 440) / 440 < 0.04, faster_measurement

                page.evaluate("() => { document.getElementById('clickOn').checked = true; document.getElementById('clickOn').dispatchEvent(new Event('change')); window.__liveContinuousClickTimes = []; }")
                page.locator("#bpm").fill("108")
                page.locator("#bpm").dispatch_event("change")
                page.locator("#seek").evaluate("""el => {
                    const audio = window.__liveAudioElements[0];
                    el.value = String(Math.round(20 / audio.duration * 1000));
                    el.dispatchEvent(new Event("input", {bubbles: true}));
                    el.dispatchEvent(new Event("change", {bubbles: true}));
                }""")
                page.wait_for_function(
                    "() => { const a=window.__liveAudioElements; return a && a.length===4 "
                    "&& a.every(x=>!x.paused&&x.currentTime>=20) "
                    "&& Math.max(...a.map(x=>x.currentTime))-Math.min(...a.map(x=>x.currentTime))<.1; }",
                    timeout=15000,
                )
                # Let the section scheduler observe the new seek position before
                # starting the slow-tempo clock measurement.
                page.wait_for_timeout(1000)
                page.evaluate("() => { window.__liveContinuousClickTimes = []; }")
                page.wait_for_function("() => window.__liveContinuousClickTimes.length >= 6", timeout=8000)
                slower_live_clicks = page.evaluate("() => window.__liveContinuousClickTimes.slice()")
                slower_live_intervals = [b - a for a, b in zip(slower_live_clicks, slower_live_clicks[1:])]
                assert all(abs(value - 60 / 108) < .08 for value in slower_live_intervals[-2:]), slower_live_intervals
                page.evaluate("() => { document.getElementById('clickOn').checked = false; document.getElementById('clickOn').dispatchEvent(new Event('change')); }")
                slower_measurement = page.evaluate("""async () => {
                    const audio = window.__liveAudioElements[0], before = audio.currentTime, wallStart = window.__liveMasterOutput.context.currentTime;
                    await new Promise(resolve => setTimeout(resolve, 1000));
                    const wallElapsed = window.__liveMasterOutput.context.currentTime - wallStart;
                    return {before, after: audio.currentTime, elapsed: audio.currentTime - before, wallElapsed, ratio: (audio.currentTime - before) / wallElapsed, playbackRate: audio.playbackRate};
                }""")
                print("LIVE -10 BPM MEASUREMENT:", slower_measurement)
                assert 0.83 <= slower_measurement["ratio"] <= 0.97, slower_measurement
                page.locator("#stop").click()
                assert not errors, errors

                # The app shell and AudioWorklet must survive a real offline reload.
                page.wait_for_function(
                    "() => navigator.serviceWorker && navigator.serviceWorker.controller",
                    timeout=20000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#offlineStatus').textContent.includes('พร้อมใช้งานออฟไลน์')",
                    timeout=20000,
                )
                page.context.set_offline(True)
                offline_response = page.reload(wait_until="load")
                assert offline_response and offline_response.status == 200, offline_response
                page.wait_for_function(
                    "() => document.querySelector('#libraryStatus').textContent.includes('1 เพลงในคลัง')",
                    timeout=15000,
                )
                page.locator("#library .song button").filter(has_text="เปิด").click()
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('พร้อมเล่น')",
                    timeout=30000,
                )
                page.locator("#play").click()
                page.wait_for_function(
                    "() => document.querySelector('#playStatus').textContent.includes('กำลังเล่น')",
                    timeout=15000,
                )
                page.wait_for_function(
                    "() => document.querySelector('#runtime').textContent.includes('DSP ready 4/4')",
                    timeout=20000,
                )
                page.locator("#stop").click()
                page.context.set_offline(False)
                browser.close()
        finally:
            server.shutdown()
            server.server_close()

    print("PASS: WebKit streamed a ~155 MB four-stem Song Pack, exercised PC/iPad key popups and live title labels, changed pitch by semitone, ran Count-ins, changed tempo, and ran all four SoundTouch AudioWorklets")


if __name__ == "__main__":
    main()
