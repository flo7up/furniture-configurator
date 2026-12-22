import { useEffect, useRef, useSyncExternalStore } from "react";
import type { FilmPlayer } from "../film/player";
import { IconClose, IconPause, IconPlay, IconReset } from "./icons";

const clock = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/**
 * Under the build film: what is being done now, and the way through it. One piece of the line per step of the
 * build guide, as long as the step takes; tap one to go there. Space plays and pauses, the arrow keys go a
 * step back or on, Escape leaves.
 */
export function FilmBar({ player, onRead, onClose }: {
  player: FilmPlayer;
  /** Open the build guide at a step (its index). */
  onRead: (step: number) => void;
  onClose: () => void;
}) {
  useSyncExternalStore(player.subscribe, () => player.version);
  const fills = useRef<(HTMLSpanElement | null)[]>([]);
  const time = useRef<HTMLSpanElement>(null);
  const { chapters, duration } = player.film;
  const k = player.chapter;
  const c = chapters[k];

  useEffect(() => {
    const show = (t: number) => {
      chapters.forEach((x, i) => {
        const el = fills.current[i];
        if (el) el.style.transform = `scaleX(${Math.min(1, Math.max(0, (t - x.t0) / (x.t1 - x.t0)))})`;
      });
      if (time.current) time.current.textContent = `${clock(t)} / ${clock(duration)}`;
    };
    show(player.t);
    return player.onTick(show);
  }, [player, chapters, duration]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return;
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowRight") player.skip(1);
      else if (e.key === "ArrowLeft") player.skip(-1);
      else if (e.key === " " && el?.tagName !== "BUTTON") player.toggle();
      else return;
      e.preventDefault();
      e.stopPropagation(); // the arrow keys fly the camera otherwise
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [player, onClose]);

  const label = player.ended ? "Watch again" : player.playing ? "Pause" : "Play";
  return (
    <section className="film-bar" aria-label="The piece being built, step by step">
      <div className="film-now" aria-live="polite">
        <span className="film-count">
          Step {k + 1} of {chapters.length}
        </span>
        <b>{c.title}</b>
        <p>{c.text}</p>
        {c.hardware.length > 0 && <p className="film-parts">{c.hardware.join(" · ")}</p>}
      </div>
      <div className="film-line" role="group" aria-label="Steps">
        {chapters.map((x, i) => (
          <button
            key={x.id}
            style={{ flexGrow: x.t1 - x.t0 }}
            className={i === k ? "now" : ""}
            onClick={() => player.seek(x.t0)}
            title={`${i + 1}. ${x.title}`}
            aria-label={`Step ${i + 1}: ${x.title}`}
            aria-current={i === k ? "step" : undefined}
          >
            <span>
              <span ref={(el) => void (fills.current[i] = el)} />
            </span>
          </button>
        ))}
      </div>
      <div className="film-keys">
        <button className="film-play" onClick={() => player.toggle()} title={label} aria-label={label}>
          {player.ended ? <IconReset width={18} height={18} /> : player.playing ? <IconPause width={18} height={18} /> : <IconPlay width={18} height={18} />}
        </button>
        <span className="film-time" ref={time} />
        <button className="film-text" onClick={() => player.faster(player.speed === 1 ? 2 : 1)} title="Speed" aria-label={`Speed ${player.speed} times`}>
          {player.speed}×
        </button>
        <span className="film-gap" />
        <button className="film-text" onClick={() => onRead(c.step)}>
          Read this step
        </button>
        <button className="film-text" onClick={onClose} title="Back to the design" aria-label="Close the film">
          <IconClose width={16} height={16} />
        </button>
      </div>
    </section>
  );
}
