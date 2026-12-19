import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const engineSource = await readFile(new URL("../metronome-engine.js", import.meta.url), "utf8");
const { StageMixMetronomeEngine } = await import("data:text/javascript;base64," + Buffer.from(engineSource).toString("base64"));

const clock = { currentTime: 0 };
const scheduled = [];
const engine = new StageMixMetronomeEngine({
  context: clock,
  lookAhead: 0.32,
  scheduleClick: (when, beat, volume, kind, beatIndex) => scheduled.push({ when, beat, volume, kind, beatIndex })
});
engine.configure({
  bpm: 120, meter: 4, rate: 1, anchorSongTime: 0, gridAnchorSongTime: 0,
  anchorContextTime: 0, clickEnabled: false, countVolume: 0.7,
  sections: [
    { id: "already-played", startBeat: 8, countInBars: 1 },
    { id: "upcoming", startBeat: 16, countInBars: 1 }
  ]
});
engine.running = true;

// The first section Count-in is scheduled and then allowed to finish.
clock.currentTime = 1.8;
engine.tick();
let first = scheduled.filter(x => x.kind === "section-count-in" && x.beatIndex >= 4 && x.beatIndex < 8);
assert.equal(first.length, 4, first);
clock.currentTime = 4.1;

// A tempo edit cancels queued future audio nodes in the transport. Model that
// cancellation here, preserving only events that have already sounded.
for (let i = scheduled.length - 1; i >= 0; i--) {
  if (scheduled[i].when > clock.currentTime + 0.012) scheduled.splice(i, 1);
}
engine.setTempo({ bpm: 90, rate: 0.75, anchorSongTime: clock.currentTime });
assert.equal(engine.handledSections.has("already-played"), true, "completed section must not be re-armed");
assert.equal(engine.handledSections.has("upcoming"), false, "upcoming section must be re-armed");

// The upcoming section is now scheduled on the new 90 BPM grid.
clock.currentTime = 5.8;
engine.tick();
const upcoming = scheduled.filter(x => x.kind === "section-count-in" && x.beatIndex >= 12 && x.beatIndex < 16);
assert.equal(upcoming.length, 4, upcoming);
const intervals = upcoming.slice(1).map((x, i) => x.when - upcoming[i].when);
assert.ok(intervals.every(x => Math.abs(x - (60 / 90) * 0.75) < 1e-9), intervals);
assert.deepEqual(upcoming.map(x => x.beat), [0, 1, 2, 3]);
assert.equal(engine.handledSections.has("upcoming"), true);

// A second tempo edit after the target has passed must not replay that section.
clock.currentTime = 8.1;
for (let i = scheduled.length - 1; i >= 0; i--) {
  if (scheduled[i].when > clock.currentTime + 0.012) scheduled.splice(i, 1);
}
engine.setTempo({ bpm: 100, rate: 100 / 120, anchorSongTime: clock.currentTime });
assert.equal(engine.handledSections.has("upcoming"), true, "completed section must stay handled after later tempo edits");
engine.stop();
console.log("PASS: tempo edits preserve completed section Count-ins and reschedule future Count-ins on the new BPM grid");
