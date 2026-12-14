import { useEffect, useRef, useState } from "react";
import { money } from "../exporters";
import { SPECIES_SWATCH } from "../three/wood";
import type { ChangeSummary, PartEdit, PartInfo, PartOption, PartPreview, Verdict } from "../types";
import { StatusIcon } from "./ChecksPanel";
import { HandleGlyph, IconClose } from "./icons";
import { ProsConsLine } from "./DesignPanel";

/** A change to a part, as the pane asks the server to preview it. */
export interface PartChange {
  edit?: string;
  value?: string | number | null;
  patch?: PartOption["patch"];
  /** The value is one of its own (the edit's `free` range), not one of its choices. */
  free?: boolean;
}

function signed(delta: number | null, currency: string): string {
  if (delta === null) return "";
  if (Math.abs(delta) < 0.005) return "same price";
  return `${delta > 0 ? "+" : "−"}${money(Math.abs(delta), currency)}`;
}

const STATUS: Record<Verdict, "pass" | "warn" | "fail"> = { pass: "pass", warn: "warn", fail: "fail", error: "fail" };

function verdictText(s: ChangeSummary): string {
  const c = s.checks;
  if (c.verdict === "error") return s.errors[0] ?? "Can't be built like this";
  if (c.verdict === "fail") return `Fails: ${(c.newly_failing.length ? c.newly_failing : c.failing).join(", ").toLowerCase()}`;
  if (c.fixed.length) return `Now passes: ${c.fixed.join(", ").toLowerCase()}`;
  return c.verdict === "warn" ? "Checks pass, with notes" : "Checks pass";
}

/** What a change does: the overall size, the parts, the checks that move, the price. */
function Consequences({ s, compact = false }: { s: ChangeSummary; compact?: boolean }) {
  const lines = compact ? s.changes.slice(0, 2) : s.changes;
  return (
    <>
      <ul className="consequences">
        {s.dims.map((d) => (
          <li key={d} className="dims">
            {d}
          </li>
        ))}
        {lines.map((c) => (
          <li key={c.label + c.detail}>
            <b>{c.label}</b> {c.detail}
          </li>
        ))}
        {(compact ? s.changes.length - lines.length + s.more : s.more) > 0 && (
          <li className="muted">and {compact ? s.changes.length - lines.length + s.more : s.more} more</li>
        )}
        {!compact &&
          s.checks.moved.map((m) => (
            <li key={m.title} className="check-move">
              {m.title}: {m.from} → {m.to}
            </li>
          ))}
      </ul>
      <div className={"consequence-foot " + STATUS[s.checks.verdict]}>
        <StatusIcon status={STATUS[s.checks.verdict]} size={14} />
        <span>{verdictText(s)}</span>
        {s.price.after !== null && (
          <span className="foot-price">
            {money(s.price.after, s.price.currency)}
            {s.price.delta !== null && <small> {signed(s.price.delta, s.price.currency)}</small>}
          </span>
        )}
      </div>
    </>
  );
}

/** The question before a change is applied: to all four legs? Only this compartment? */
function Confirm({
  preview, busy, onApply, onCancel, onHover,
}: {
  preview: PartPreview;
  busy: boolean;
  onApply: (o: PartOption) => void;
  onCancel: () => void;
  onHover: (focus: string[] | null) => void;
}) {
  const many = preview.options.length > 1;
  const nothing = preview.options.every((o) => o.summary.changes.length === 0);
  return (
    <div className={"part-confirm" + (busy ? " busy" : "")} role="dialog" aria-label={preview.title}>
      <div className="confirm-title">{preview.title}</div>
      {preview.why && <p className="confirm-why">{preview.why}</p>}
      {!many && <Consequences s={preview.options[0].summary} />}
      <div className={"confirm-options" + (many ? " many" : "")}>
        {!nothing &&
          preview.options.map((o, i) => (
            <button
              key={o.scope}
              className={"confirm-option" + (i === 0 ? " primary" : "") + (o.summary.checks.verdict === "fail" ? " fails" : "")}
              disabled={o.summary.checks.verdict === "error"}
              onMouseEnter={() => onHover(o.summary.focus)}
              onFocus={() => onHover(o.summary.focus)}
              onMouseLeave={() => onHover(null)}
              onClick={() => onApply(o)}
            >
              <span className="opt-label">{o.label}</span>
              {many && <Consequences s={o.summary} compact />}
            </button>
          ))}
        <button className="btn ghost confirm-cancel" onClick={onCancel}>
          {nothing ? "Close" : "Cancel"}
        </button>
      </div>
    </div>
  );
}

/** A number in a field with − and + beside it; with `slider`, a slider under it as well. A change counts once it
 * is typed (Enter or leaving the field), stepped, or the slider is let go. */
function NumberField({
  label, value, min, max, step, unit, slider = false, onCommit,
}: {
  label: string;
  value: number;
  min?: number;
  max?: number;
  step: number;
  unit?: string;
  slider?: boolean;
  onCommit: (v: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  const latest = useRef(draft);
  latest.current = draft;
  useEffect(() => setDraft(String(value)), [value]);
  const lo = min ?? -Infinity;
  const hi = max ?? Infinity;
  const commit = (v: number) => {
    if (!Number.isFinite(v)) return setDraft(String(value));
    const c = Math.min(hi, Math.max(lo, Math.round(v)));
    setDraft(String(c));
    if (c !== value) onCommit(c);
  };
  const shown = Number(draft);
  return (
    <div className={"part-number" + (slider ? " with-slider" : "")}>
      <div className="part-number-row">
        <button className="step" onClick={() => commit(value - step)} disabled={value - step < lo} aria-label={`${label} −${step}`}>
          −
        </button>
        <input
          type="number"
          value={draft}
          min={min}
          max={max}
          aria-label={label}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => commit(Number(draft))}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit(Number(draft));
          }}
        />
        <span className="unit">{unit}</span>
        <button className="step" onClick={() => commit(value + step)} disabled={value + step > hi} aria-label={`${label} +${step}`}>
          +
        </button>
        {min !== undefined && max !== undefined && (
          <span className="range">
            {min}–{max} {unit}
          </span>
        )}
      </div>
      {slider && min !== undefined && max !== undefined && max > min && (
        <input
          type="range"
          className="part-slider"
          min={min}
          max={max}
          step={1}
          value={Number.isFinite(shown) ? Math.min(max, Math.max(min, shown)) : value}
          aria-label={`${label} slider`}
          style={{ ["--p" as string]: `${(((Number.isFinite(shown) ? shown : value) - min) / (max - min)) * 100}%` }}
          onChange={(e) => setDraft(e.target.value)}
          onPointerUp={() => commit(Number(latest.current))}
          onKeyUp={(e) => {
            if (e.key.startsWith("Arrow") || e.key === "Home" || e.key === "End" || e.key.startsWith("Page")) {
              commit(Number(latest.current));
            }
          }}
        />
      )}
    </div>
  );
}

function NumberEdit({ edit, onCommit }: { edit: PartEdit; onCommit: (v: number) => void }) {
  return (
    <NumberField
      label={edit.label}
      value={Number(edit.value ?? 0)}
      min={edit.min}
      max={edit.max}
      step={edit.measure ? 10 : (edit.step ?? 5)}
      unit={edit.unit}
      onCommit={onCommit}
    />
  );
}

function ChoiceEdit({
  edit, currency, onPick, onFree,
}: {
  edit: PartEdit;
  currency: string;
  onPick: (v: string | number) => void;
  onFree: (v: number) => void;
}) {
  const wood = edit.id === "species";
  const hw = edit.control === "hardware";
  const thick = edit.id === "thickness";
  const most = thick ? Math.max(...(edit.choices ?? []).map((c) => Number(c.value) || 0), 1) : 1;
  const free = edit.free;
  // a value of its own holds: none of the choices is the one in use
  const custom = !!free && free.value !== null;
  const [open, setOpen] = useState(custom);
  useEffect(() => {
    if (custom) setOpen(true);
  }, [custom]);
  return (
    <>
      <div className={"part-choices" + (wood ? " wood" : "")}>
        {(edit.choices ?? []).map((c) => {
          const active = !custom && String(c.value) === String(edit.value);
          const sub = active
            ? "now"
            : !c.ok
              ? hw || thick ? "doesn't fit" : "not stocked"
              : c.note && !wood ? c.note : signed(c.delta, currency) || c.note || (hw ? "same price" : "");
          return (
            <button
              key={String(c.value)}
              className={"part-choice" + (active ? " active" : "") + (c.verdict === "fail" ? " fails" : "")}
              disabled={!c.ok}
              title={c.ok ? (c.verdict === "fail" ? "Fails a check" : c.blurb || c.note) : c.reason}
              aria-pressed={active}
              onClick={() => !active && onPick(c.value)}
            >
              <span className="choice-main">
                {wood && <span className="swatch" style={{ background: SPECIES_SWATCH[String(c.value)] ?? "#ccc" }} />}
                {thick && (
                  <span className="thk-glyph" aria-hidden style={{ height: `${Math.max(3, (12 * Number(c.value)) / most)}px` }} />
                )}
                {c.shape && <HandleGlyph shape={c.shape} finish={c.finish ?? "wood"} />}
                {c.label}
              </span>
              <span className="choice-sub">{sub}</span>
            </button>
          );
        })}
        {free && (
          <button
            className={"part-choice free" + (custom ? " active" : "") + (open ? " open" : "")}
            aria-pressed={custom}
            aria-expanded={open}
            title={`Any value from ${free.min} to ${free.max} ${free.unit}`}
            onClick={() => setOpen((o) => !o)}
          >
            <span className="choice-main">{custom ? `${free.value} ${free.unit}` : "Custom"}</span>
            <span className="choice-sub">{custom ? "now" : `${free.min}–${free.max} ${free.unit}`}</span>
          </button>
        )}
      </div>
      {free && open && (
        <div className="part-free">
          <NumberField
            label={`${edit.label}, your own`}
            value={free.value ?? free.now}
            min={free.min}
            max={free.max}
            step={5}
            unit={free.unit}
            slider
            onCommit={onFree}
          />
        </div>
      )}
    </>
  );
}

/** What speaks for and against the choice in use, and (folded away) every choice side by side. */
function ChoicePros({ edit }: { edit: PartEdit }) {
  const choices = edit.choices ?? [];
  if (!choices.some((c) => c.pros || c.cons)) return null;
  const now = choices.find((c) => String(c.value) === String(edit.value));
  return (
    <>
      <ProsConsLine item={now} />
      <details className="disclose compare">
        <summary>Compare</summary>
        <ul>
          {choices.map((c) => (
            <li key={String(c.value)} className={c === now ? "current" : ""}>
              <b>{c.label}</b>
              <ProsConsLine item={c} />
            </li>
          ))}
        </ul>
      </details>
    </>
  );
}

export function PartPanel({
  partId, info, stale, error, preview, previewBusy, canAsk, undo,
  onPreview, onApply, onCancel, onHover, onClose, onAsk, onUndo,
}: {
  partId: string;
  info: PartInfo | null;
  /** The info is from before the last change: shown dimmed while the new one loads. */
  stale: boolean;
  error: string | null;
  preview: PartPreview | null;
  previewBusy: boolean;
  canAsk: boolean;
  undo: string | null;
  onPreview: (change: PartChange) => void;
  onApply: (o: PartOption) => void;
  onCancel: () => void;
  onHover: (focus: string[] | null) => void;
  onClose: () => void;
  onAsk: () => void;
  onUndo: () => void;
}) {
  const p = info?.part;
  const g = p?.group;
  const currency = info?.currency ?? "CHF";
  return (
    <div className="part-pane" aria-label="Selected part">
      <header className="part-head">
        {p && <span className="swatch big" style={{ background: SPECIES_SWATCH[p.species] ?? "#ccc" }} />}
        <div className="part-head-text">
          <div className="part-title">{p?.name ?? "Part"}</div>
          {p && g && (
            <div className="part-sub">
              {p.own ? "Designed for this piece · " : g.count > 1 ? `${g.index} of ${g.count} ${g.many} · ` : ""}
              {p.species_name} · {p.length_mm} × {p.width_mm} × {p.thickness_mm} mm
            </div>
          )}
        </div>
        <button className="tabs-close" onClick={onClose} aria-label="Close" title="Close">
          <IconClose width={16} height={16} />
        </button>
      </header>
      <div className={"side-scroll part-scroll" + (stale ? " stale" : "")}>
        {!info && !error && <p className="part-loading">Looking at this part…</p>}
        {error && !info && <p className="part-loading">{error}</p>}
        {info && p && g && (
          <div className="panel-body">
            {(info.suggestions.length > 0 || canAsk) && (
              <section>
                <h3>Suggestions</h3>
                {info.suggestions.map((s) => (
                  <button
                    key={s.id}
                    className="part-suggestion"
                    onClick={() => onPreview({ patch: s.patch, edit: s.edit, value: s.value })}
                    onMouseEnter={() => onHover(s.summary.focus)}
                    onMouseLeave={() => onHover(null)}
                  >
                    <span className="sug-head">
                      <b>{s.title}</b>
                      <span className="sug-price">
                        {s.summary.price.delta !== null
                          ? signed(s.summary.price.delta, currency)
                          : money(s.summary.price.after, currency)}
                      </span>
                    </span>
                    <span className="sug-reason">{s.reason}</span>
                    {s.summary.checks.moved[0] && (
                      <span className="sug-check">
                        {s.summary.checks.moved[0].title}: {s.summary.checks.moved[0].from} → {s.summary.checks.moved[0].to}
                      </span>
                    )}
                  </button>
                ))}
                {canAsk && (
                  <button className="ask-team" onClick={onAsk}>
                    <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                      <path d="M4 5h16v11H9l-5 4z" />
                    </svg>
                    Ask the design team about this {g.one}
                  </button>
                )}
              </section>
            )}
            <section>
              <h3>Change it</h3>
              {info.edits.map((e) => (
                <div className="part-edit" key={e.id}>
                  <div className="part-edit-head">
                    <label>{e.label}</label>
                    {e.scope ? (
                      <span className="part-edit-scope">{e.scope}</span>
                    ) : (
                      e.group && g.count > 1 && <span className="part-edit-scope">all {g.count} {g.many}</span>
                    )}
                  </div>
                  {e.kind === "number" ? (
                    <NumberEdit edit={e} onCommit={(v) => onPreview({ edit: e.id, value: v })} />
                  ) : (
                    <ChoiceEdit
                      edit={e}
                      currency={currency}
                      onPick={(v) => onPreview({ edit: e.id, value: v })}
                      onFree={(v) => onPreview({ edit: e.id, value: v, free: true })}
                    />
                  )}
                  {e.kind === "choice" && <ChoicePros edit={e} />}
                  {e.note && <p className="field-note">{e.note}</p>}
                  {e.reset && (
                    <button className="link" onClick={() => onPreview({ edit: e.id, value: "", patch: e.reset!.patch })}>
                      {e.reset.label}
                    </button>
                  )}
                </div>
              ))}
              <p className="fine">
                Cut from {p.stock_item}. Every change is checked and priced before you apply it.
              </p>
            </section>
          </div>
        )}
      </div>
      {preview && preview.part === partId ? (
        <Confirm preview={preview} busy={previewBusy} onApply={onApply} onCancel={onCancel} onHover={onHover} />
      ) : (
        undo && (
          <div className="part-undo" role="status">
            <span>{undo}</span>
            <button className="link" onClick={onUndo}>
              Undo
            </button>
          </div>
        )
      )}
    </div>
  );
}
