import { useEffect, useRef, useState } from "react";
import { patchIsIn, priceLabel, type Choice, type ChoiceGlyph, type ChoiceSet } from "../choices";
import { useChoicePictures } from "../three/Thumbs";
import type { DesignSpec } from "../types";
import { SPECIES_SWATCH } from "../three/wood";
import { HandleGlyph } from "./icons";

/** True once the element has been on screen: pictures are only made for cards someone can see. */
function useSeen(ref: React.RefObject<HTMLElement | null>): boolean {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setSeen(true);
    });
    io.observe(el);
    return () => io.disconnect();
  }, [ref, seen]);
  return seen;
}

/** Where 3D is not available: the handle drawn, or the colour or wood as a swatch. */
function Drawing({ glyph }: { glyph: ChoiceGlyph | null }) {
  if (glyph?.kind === "handle") {
    return (
      <span className="choice-drawn">
        <HandleGlyph shape={glyph.shape} finish={glyph.finish} />
      </span>
    );
  }
  const colour = glyph?.kind === "colour" ? glyph.colour : glyph?.kind === "wood" ? SPECIES_SWATCH[glyph.species] : null;
  return <span className="choice-drawn">{colour && <span className="choice-swatch" style={{ background: colour }} />}</span>;
}

function sub(c: Choice, tapped: boolean): { text: string; warn: boolean } {
  if (!c.ok) return { text: "Needs a fix", warn: true };
  if (c.current && !tapped) return { text: "Now", warn: false };
  return { text: priceLabel(c) ?? "", warn: false };
}

/**
 * A few ways to go, as cards with a picture of the person's own piece with each. A tap puts the choice into
 * the design; a second tap on it takes it back. The line below says what speaks for the card in focus.
 */
export function ChoiceCards({
  set, spec, disabled, onPick, pick = false,
}: {
  set: Omit<ChoiceSet, "at">;
  /** The design now: a card whose change is in it shows as picked. */
  spec?: DesignSpec;
  disabled: boolean;
  onPick: (choice: Choice) => void;
  /** One of the cards always stands for the design (a step of the guided path): a tap moves to another, and
   * there is nothing to take back. */
  pick?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const seen = useSeen(box);
  const pictures = useChoicePictures(seen ? set : null);
  const [focus, setFocus] = useState<string | null>(null);
  const inSpec = spec ? set.choices.filter((c) => patchIsIn(spec, c.patch)) : [];
  const tapped = inSpec.length > 0;
  // a step's cards: the one just tapped, otherwise the one the design already is
  const one = pick ? (inSpec[0] ?? set.choices.find((c) => c.current) ?? null) : null;
  const on = new Set(pick ? (one ? [one.id] : []) : inSpec.map((c) => c.id));
  const picked = set.choices.find((c) => on.has(c.id)) ?? null;
  const details = pick && set.choices.some((c) => c.detail);
  const inFocus = set.choices.find((c) => c.id === focus) ?? null;
  let caption: React.ReactNode;
  if (inFocus && pick && !inFocus.why && inFocus.ok) {
    caption = null; // a step's card with nothing more to say than its name
  } else if (inFocus) {
    caption = (
      <>
        <b>{inFocus.label}</b>
        {inFocus.why ? ` ${inFocus.why}` : ""}
        {!inFocus.ok && inFocus.failed.length > 0 && <span className="choices-warn"> Fails: {inFocus.failed.join(", ")}.</span>}
      </>
    );
  } else if (pick) {
    caption = picked?.why ? (
      <>
        <b>{picked.label}</b> {picked.why}
      </>
    ) : null;
  } else if (picked) {
    caption = (
      <>
        <b>{picked.label}</b> is in your design now. Tap it again to take it back.
      </>
    );
  } else {
    caption = <span className="choices-hint">Tap one to put it into your design.</span>;
  }
  return (
    <div className={"choices" + (pick ? " pick" : "")} ref={box}>
      {set.question && <div className="choices-q">{set.question}</div>}
      <div
        className={"choices-row" + (set.choices.length % 2 === 0 && set.choices.length < 6 ? " pairs" : "")}
        role="group"
        aria-label={set.question || "Choices"}
      >
        {set.choices.map((c) => {
          const isOn = on.has(c.id);
          const pic = pictures[c.id];
          const s = isOn && pick && c.ok ? { text: "Now", warn: false } : sub(c, pick ? tapped : !!picked);
          return (
            <button
              key={c.id}
              type="button"
              aria-pressed={isOn}
              className={"choice" + (isOn ? " on" : "") + (!c.ok ? " failing" : "")}
              disabled={disabled}
              onClick={() => (pick && isOn ? undefined : onPick(c))}
              onMouseEnter={() => setFocus(c.id)}
              onMouseLeave={() => setFocus(null)}
              onFocus={() => setFocus(c.id)}
              onBlur={() => setFocus(null)}
              title={c.why || c.label}
            >
              <span className={"choice-pic" + (pic === undefined ? " loading" : "")}>
                {pic ? <img src={pic} alt="" draggable={false} /> : pic === null ? <Drawing glyph={c.glyph} /> : null}
                {isOn && (
                  <span className="choice-tick" aria-hidden>
                    <svg viewBox="0 0 16 16" width="11" height="11">
                      <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </span>
                )}
              </span>
              <span className="choice-label">{c.label}</span>
              {details && <span className="choice-detail">{c.detail}</span>}
              <span className={"choice-sub" + (s.warn ? " warn" : "")}>{s.text}</span>
            </button>
          );
        })}
      </div>
      {caption !== null && (
        <div className="choices-why" aria-live="polite">
          {caption}
        </div>
      )}
    </div>
  );
}
