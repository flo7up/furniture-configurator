import type { Choice } from "../choices";
import type { StepData } from "../steps";
import type { DesignSpec } from "../types";
import { ChoiceCards } from "./ChoiceCards";
import { IconCheck, IconPlay } from "./icons";

/**
 * The path at the top of the left column: the steps this piece has, the one in view, and the chat at its end.
 * Any step can be opened at any time; the order is a suggestion, not a lock.
 */
export function StepRail({
  steps, active, chat, disabled, onStep, onChat,
}: {
  steps: { id: string; title: string }[];
  /** The step in view; null while the chat is. */
  active: string | null;
  /** The step the path stands at while the chat is in view. */
  chat: string | null;
  /** Nothing is designed yet: only the first step can be opened. */
  disabled: boolean;
  onStep: (id: string) => void;
  onChat: () => void;
}) {
  const at = steps.findIndex((s) => s.id === (active ?? chat));
  return (
    <nav className="rail" aria-label="Steps">
      <ol>
        {steps.map((s, i) => (
          <li key={s.id} className={(s.id === active ? "active" : "") + (i < at ? " passed" : "")}>
            <button
              type="button"
              onClick={() => onStep(s.id)}
              disabled={disabled && i > 0}
              aria-current={s.id === active ? "step" : undefined}
            >
              <span className="rail-dot" aria-hidden>
                {i < at ? <IconCheck width={11} height={11} /> : i + 1}
              </span>
              <span className="rail-name">{s.title}</span>
            </button>
          </li>
        ))}
      </ol>
      <button
        type="button"
        className={"rail-chat" + (active === null ? " active" : "")}
        onClick={onChat}
        aria-pressed={active === null}
        title="Chat with the design team"
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-4.5 3.5V17H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z" />
        </svg>
        <span className="rail-name">Chat</span>
      </button>
    </nav>
  );
}

/** What the last step shows: where the design stands, and the ways on from here. */
export interface BuildFacts {
  /** null while the design is being built. */
  ok: boolean | null;
  checks: number;
  failing: string[];
  total: string | null;
  work: string | null;
  saved: boolean;
  onGuide: () => void;
  /** Play the piece being built in the 3D view. */
  onWatch: () => void;
  /** Draw and download the PDF manual; `manual` is the button's text (it counts the drawings while it works). */
  onManual: () => void;
  manual: string;
  making: boolean;
  onList: () => void;
  onChecks: () => void;
  onSave: () => void;
  /** Ask the design team to look the piece over; undefined where the chat is not set up. */
  onReview?: () => void;
}

function BuildStep({ b }: { b: BuildFacts }) {
  return (
    <div className="pstep-build">
      {b.ok === null ? (
        <p className="pstep-status">Checking your design…</p>
      ) : b.ok ? (
        <p className="pstep-status ok">
          <span className="pstep-badge" aria-hidden>
            <IconCheck width={12} height={12} />
          </span>
          <span>
            <b>Your design passes all {b.checks} checks.</b>
            {b.total && <> Wood, fittings and finish come to about {b.total}.</>}
            {b.work && <> Plan about {b.work} of work.</>}
          </span>
        </p>
      ) : (
        <p className="pstep-status fail">
          <span className="pstep-badge" aria-hidden>
            !
          </span>
          <span>
            <b>One thing needs a fix first:</b> {b.failing[0] ?? "the design cannot be built as it is"}. The red note in
            the 3D view offers a fix with one tap.
          </span>
        </p>
      )}
      <div className="pstep-actions">
        <button className="btn primary" onClick={b.onGuide} disabled={!b.ok}>
          Open the build guide
        </button>
        <button className="btn" onClick={b.onWatch} disabled={!b.ok}>
          <IconPlay width={15} height={15} /> Watch it being built
        </button>
        <button className="btn" onClick={b.onManual} disabled={!b.ok || b.making} title="A PDF with a drawing of every step">
          {b.manual}
        </button>
        <button className="btn" onClick={b.onList} disabled={!b.ok}>
          Shopping list
        </button>
        <button className="btn" onClick={b.onChecks}>
          See the checks
        </button>
        <button className="btn" onClick={b.onSave} disabled={b.saved}>
          {b.saved ? "Saved" : "Save the design"}
        </button>
      </div>
      {b.onReview && b.ok && (
        <div className="pstep-review">
          <span>Before you buy the wood, the design team can look the piece over. It takes about half a minute.</span>
          <button className="btn small" onClick={b.onReview}>
            Ask the team
          </button>
        </div>
      )}
    </div>
  );
}

/**
 * One step of the path: what it asks, as rows of cards with a picture of the person's own piece, and the way
 * to the step before and after. A tap on a card changes the design at once; nothing has to be confirmed.
 */
export function StepPanel({
  data, title, number, count, spec, busy, stale = false, failed = false, onRetry, prev, next, build, onPick, onGo,
  onGallery, onAll, onHide,
}: {
  /** The step's cards; null while they are fetched. */
  data: StepData | null;
  title: string;
  number: number;
  count: number;
  spec: DesignSpec;
  busy: boolean;
  /** The cards belong to the design before the last change: their prices and "now" are being worked out again. */
  stale?: boolean;
  /** The cards for the design as it is could not be fetched. */
  failed?: boolean;
  onRetry?: () => void;
  prev: { id: string; title: string } | null;
  next: { id: string; title: string } | null;
  /** Set on the last step. */
  build: BuildFacts | null;
  onPick: (choice: Choice) => void;
  onGo: (id: string) => void;
  /** The first step: its way back is the gallery of pieces. */
  onGallery?: () => void;
  onAll: () => void;
  /** Leave the path for the chat; undefined where the chat is not there (the steps are the way through). */
  onHide?: () => void;
}) {
  return (
    <div className="pstep" aria-label={`Step ${number} of ${count}: ${title}`}>
      <div className="pstep-head">
        <span className="pstep-count">
          Step {number} of {count}
        </span>
        <h2>{title}</h2>
        {data?.intro && <p className="pstep-intro">{data.intro}</p>}
      </div>
      {!data ? (
        <div className="pstep-loading" aria-hidden>
          <span />
          <span />
          <span />
        </div>
      ) : (
        <div className={"pstep-body" + (stale ? " stale" : "")} aria-busy={stale && !failed}>
          {data.sets.map((set) => (
            <ChoiceCards key={set.key} set={set} spec={spec} disabled={busy || stale} onPick={onPick} pick />
          ))}
          {!build && data.sets.length === 0 && (
            <p className="pstep-none">There is nothing to choose here for the piece as it stands now.</p>
          )}
          {data.hint && <p className="pstep-hint">{data.hint}</p>}
          {build && <BuildStep b={build} />}
        </div>
      )}
      {failed && (
        <p className="pstep-failed" role="alert">
          The choices could not be updated for your design.{" "}
          {onRetry && (
            <button className="link" onClick={onRetry}>
              Try again
            </button>
          )}
        </p>
      )}
      <div className="pstep-foot">
        {prev ? (
          <button className="btn ghost" onClick={() => onGo(prev.id)}>
            ← Back
          </button>
        ) : onGallery ? (
          <button className="btn ghost" onClick={onGallery} title="Pick another kind of furniture">
            ← Other pieces
          </button>
        ) : (
          <span />
        )}
        {next && (
          <button className="btn primary" onClick={() => onGo(next.id)}>
            Next: {next.title} →
          </button>
        )}
      </div>
      <div className="pstep-more">
        <button className="link" onClick={onAll}>
          All options
        </button>
        {onHide && (
          <>
            <span aria-hidden>·</span>
            <button className="link" onClick={onHide}>
              Hide the steps
            </button>
          </>
        )}
      </div>
    </div>
  );
}
