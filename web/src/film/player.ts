import type { Film } from "./plan";

/**
 * Plays a build film: the clock, whether it runs and how fast. The 3D view ticks it once per frame; the bar
 * under the view shows it and moves it. Changes a person can see in the controls (play, pause, a new step)
 * go to `subscribe`; the running clock goes to `onTick`, so nothing re-renders on every frame.
 */
export class FilmPlayer {
  t = 0;
  playing = true;
  speed = 1;
  /** Bumped with every change `subscribe` tells of. */
  version = 0;
  private subs = new Set<() => void>();
  private ticks = new Set<(t: number) => void>();

  constructor(readonly film: Film) {}

  get chapter() {
    return this.film.chapterAt(this.t);
  }

  get ended() {
    return this.t >= this.film.duration - 1e-6;
  }

  subscribe = (fn: () => void) => {
    this.subs.add(fn);
    return () => void this.subs.delete(fn);
  };

  onTick(fn: (t: number) => void) {
    this.ticks.add(fn);
    return () => void this.ticks.delete(fn);
  }

  private set(t: number, change = false) {
    const before = this.chapter;
    const over = this.ended;
    this.t = Math.min(this.film.duration, Math.max(0, t));
    if (this.ended && this.playing) this.playing = false;
    if (change || before !== this.chapter || over !== this.ended) {
      this.version++;
      this.subs.forEach((f) => f());
    }
    this.ticks.forEach((f) => f(this.t));
  }

  /** One frame of `dt` seconds. */
  tick(dt: number) {
    if (this.playing) this.set(this.t + dt * this.speed);
  }

  toggle() {
    if (this.ended) this.t = 0;
    this.playing = !this.playing;
    this.set(this.t, true);
  }

  faster(speed: number) {
    this.speed = speed;
    this.set(this.t, true);
  }

  seek(t: number) {
    this.set(t, true);
  }

  /** To the start of the step `by` steps away; going back within a step first goes to its own start. */
  skip(by: number) {
    const c = this.film.chapters;
    const k = this.chapter;
    const back = by < 0 && this.t > c[k].t0 + 1.2 ? 0 : by;
    const to = c[Math.min(c.length - 1, Math.max(0, k + back))];
    this.seek(k + by >= c.length ? this.film.duration : to.t0);
  }
}
