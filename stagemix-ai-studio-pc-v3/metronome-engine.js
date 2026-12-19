// StageMix PC V3 — single metronome clock for Click and Count-in.
// The AudioContext clock is the scheduling authority. Song-time beat positions
// are mapped onto it once per transport start; every click is scheduled here.
export class StageMixMetronomeEngine {
  constructor({ context, scheduleClick, lookAhead = 0.32, tickMs = 20 }) {
    if (!context || typeof scheduleClick !== "function") throw new TypeError("AudioContext and scheduleClick are required");
    this.context = context;
    this.scheduleClick = scheduleClick;
    this.lookAhead = Math.max(0.08, Number(lookAhead) || 0.32);
    this.tickMs = Math.max(10, Number(tickMs) || 20);
    this.timer = null;
    this.running = false;
    this.bpm = 120;
    this.meter = 4;
    this.rate = 1;
    this.anchorSongTime = 0;
    this.anchorContextTime = 0;
    this.gridAnchorSongTime = 0;
    this.nextBeat = 0;
    this.sections = [];
    this.handledSections = new Set();
    this.clickEnabled = true;
    this.clickVolume = 0.5;
    this.countVolume = 0.5;
  }

  configure({ bpm, meter, rate = 1, anchorSongTime = 0, gridAnchorSongTime = anchorSongTime, anchorContextTime, sections = [], clickEnabled = true, clickVolume = 0.5, countVolume = 0.5 }) {
    const nextBpm = Number(bpm), nextMeter = Number(meter), nextRate = Number(rate);
    if (!Number.isFinite(nextBpm) || nextBpm < 40 || nextBpm > 240) throw new RangeError("BPM must be between 40 and 240");
    if (!Number.isInteger(nextMeter) || nextMeter < 1 || nextMeter > 12) throw new RangeError("Meter must be an integer from 1 to 12");
    if (!Number.isFinite(nextRate) || nextRate <= 0) throw new RangeError("Playback rate must be positive");
    this.bpm = nextBpm;
    this.meter = nextMeter;
    this.rate = nextRate;
    this.anchorSongTime = Math.max(0, Number(anchorSongTime) || 0);
    this.anchorContextTime = Number.isFinite(Number(anchorContextTime)) ? Number(anchorContextTime) : this.context.currentTime;
    this.gridAnchorSongTime = Math.max(0, Number(gridAnchorSongTime) || 0);
    this.sections = Array.isArray(sections) ? sections.map((section, index) => ({ ...section, _key: section.id ?? index })) : [];
    this.clickEnabled = Boolean(clickEnabled);
    this.clickVolume = Math.max(0, Math.min(1, Number(clickVolume) || 0));
    this.countVolume = Math.max(0, Math.min(1, Number(countVolume) || 0));
    this.nextBeat = this.findBeatAtOrAfter(this.anchorSongTime);
    this.handledSections.clear();
    return this;
  }

  period() { return 60 / this.bpm; }

  songTimeAt(contextTime) {
    return this.anchorSongTime + (Number(contextTime) - this.anchorContextTime) * this.rate;
  }

  contextTimeAt(songTime) {
    return this.anchorContextTime + (Number(songTime) - this.anchorSongTime) / this.rate;
  }

  // A metronome is a uniform BPM grid anchored by Beat 1 offset.
  // Transient-by-transient beat estimates do not change its tempo.
  beatSongTime(index) {
    return this.gridAnchorSongTime + index * this.period() * this.rate;
  }

  findBeatAtOrAfter(songTime) {
    const sourcePeriod = this.period() * this.rate;
    const position = (songTime - this.gridAnchorSongTime) / sourcePeriod;
    const nearest = Math.round(position);
    return Math.max(0, Math.abs(this.gridAnchorSongTime + nearest * sourcePeriod - songTime) <= 0.06 ? nearest : Math.ceil(position - 1e-7));
  }

  start() {
    this.stop();
    this.running = true;
    this.nextBeat = this.findBeatAtOrAfter(this.songTimeAt(this.context.currentTime));
    this.timer = setInterval(() => this.tick(), this.tickMs);
    this.tick();
  }

  stop() {
    if (this.timer !== null) clearInterval(this.timer);
    this.timer = null;
    this.running = false;
  }

  setTempo({ bpm, rate = this.rate, anchorSongTime }) {
    const predictedSongTime = this.songTimeAt(this.context.currentTime);
    const currentSongTime = Number.isFinite(Number(anchorSongTime)) ? Number(anchorSongTime) : predictedSongTime;
    const next = Number(bpm), nextRate = Number(rate);
    if (!Number.isFinite(next) || next < 40 || next > 240 || !Number.isFinite(nextRate) || nextRate <= 0) throw new RangeError("Invalid tempo or playback rate");
    this.bpm = next;
    this.rate = nextRate;
    this.anchorSongTime = currentSongTime;
    this.anchorContextTime = this.context.currentTime;
    // Re-anchor on the actual media position and continue at the next grid beat.
    this.nextBeat = this.findBeatAtOrAfter(currentSongTime + 0.061);
    // Tempo changes cancel already queued audio nodes in the transport.
    // Keep sections that have fully passed marked as handled, but re-arm any
    // not-yet-reached section so its Count-in is rebuilt on the new BPM grid.
    const songNow = this.songTimeAt(this.context.currentTime);
    for (const section of this.sections) {
      const bars = Number(section.countInBars) || 0;
      const startBeat = Number(section.startBeat);
      if (bars < 1 || !Number.isInteger(startBeat)) continue;
      const targetSong = this.beatSongTime(startBeat);
      if (targetSong > songNow - 0.03) this.handledSections.delete(section._key);
    }
    if (this.running) this.tick();
  }

  setClickEnabled(enabled) {
    const next = Boolean(enabled), wasEnabled = this.clickEnabled;
    this.clickEnabled = next;
    if (next && !wasEnabled && this.running) {
      this.nextBeat = this.findBeatAtOrAfter(this.songTimeAt(this.context.currentTime) + 0.061);
      this.tick();
    }
  }

  scheduleCountIn({ bars, meter = this.meter, startContextTime = this.context.currentTime + 0.08, volume = this.countVolume }) {
    const nBars = Number(bars), nMeter = Number(meter);
    if (!Number.isInteger(nBars) || nBars < 1 || nBars > 8 || !Number.isInteger(nMeter) || nMeter < 1 || nMeter > 12) throw new RangeError("Invalid Count-in length");
    const total = nBars * nMeter, period = 60 / this.bpm;
    for (let i = 0; i < total; i++) this.scheduleClick(startContextTime + i * period, i % nMeter, volume, "count-in", i);
    return { startContextTime, endContextTime: startContextTime + total * period, duration: total * period, beats: total };
  }

  tick() {
    if (!this.running) return;
    const now = this.context.currentTime, horizon = now + this.lookAhead;
    const songNow = this.songTimeAt(now);
    // Schedule section Count-ins from the same beat grid and same AudioContext clock.
    for (const section of this.sections) {
      const bars = Number(section.countInBars) || 0, startBeat = Number(section.startBeat);
      if (bars < 1 || !Number.isInteger(startBeat) || this.handledSections.has(section._key)) continue;
      const firstBeat = startBeat - bars * this.meter;
      if (firstBeat < 0) continue;
      const firstSong = this.beatSongTime(firstBeat), targetSong = this.beatSongTime(startBeat);
      if (!Number.isFinite(firstSong) || !Number.isFinite(targetSong) || targetSong <= firstSong) continue;
      const firstContext = this.contextTimeAt(firstSong);
      if (firstContext <= horizon && targetSong > songNow - 0.03) {
        this.handledSections.add(section._key);
        for (let i = firstBeat; i < startBeat; i++) {
          const when = this.contextTimeAt(this.beatSongTime(i));
          if (when >= now - 0.06) this.scheduleClick(Math.max(now + 0.005, when), (i - firstBeat) % this.meter, this.countVolume, "section-count-in", i);
        }
      }
    }
    // Ordinary Click is emitted by this same scheduler and omitted inside a
    // section Count-in window, so the user never hears doubled clicks.
    while (this.nextBeat < Number.MAX_SAFE_INTEGER) {
      const songBeat = this.beatSongTime(this.nextBeat);
      const when = this.contextTimeAt(songBeat);
      if (when > horizon) break;
      const index = this.nextBeat++;
      if (when < now - 0.06 || !this.clickEnabled) continue;
      const mutedBySection = this.sections.some(section => {
        const bars = Number(section.countInBars) || 0, start = Number(section.startBeat);
        return bars > 0 && Number.isInteger(start) && index >= start - bars * this.meter && index < start;
      });
      if (!mutedBySection) this.scheduleClick(Math.max(now + 0.005, when), index % this.meter, this.clickVolume, "click", index);
    }
  }
}
