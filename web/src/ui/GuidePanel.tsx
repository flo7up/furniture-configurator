import type { CatalogInfo, GoodResult } from "../types";
import { CutList, inWords } from "./CutList";
import { DrillPlan, type RowFocus } from "./DrillPlan";
import { IconArrow, IconPlay, IconPrint } from "./icons";

/** The PDF manual button's words while its pictures are drawn. */
export function manualLabel(m: { done: number; total: number } | null, idle = "PDF manual") {
  if (!m) return idle;
  return m.done >= m.total ? "Laying out…" : `Drawing ${Math.min(m.done + 1, m.total)} of ${m.total}…`;
}

export function RuleChips({ rules, catalog }: { rules: string[]; catalog: CatalogInfo }) {
  if (!rules.length) return null;
  return (
    <div className="rules">
      {rules.map((r) => (
        <span key={r} className="rule" title={catalog.rules[r] ?? r}>
          {(catalog.rules[r] ?? r).split(":")[0]}
        </span>
      ))}
    </div>
  );
}

export function GuidePanel({
  catalog, good, step, setStep, onManual, manual, onWatch, onReview, reviewBusy, drillFocus,
}: {
  catalog: CatalogInfo;
  good: GoodResult;
  step: number;
  setStep: (n: number) => void;
  /** Make and download the PDF build manual with a drawing of every step. */
  onManual: () => void;
  /** Pictures drawn so far while the PDF is being made; null when idle. */
  manual: { done: number; total: number } | null;
  /** Play the whole build in the 3D view. */
  onWatch: () => void;
  /** Ask the design team for a review before building (given where the chat is set up). */
  onReview?: () => void;
  reviewBusy?: boolean;
  /** Drill-plan rows picked to show their holes in 3D. */
  drillFocus?: RowFocus;
}) {
  const steps = good.steps;
  return (
    <div className="panel-body guide">
      <section>
        <div className="section-head">
          <h3>Build guide</h3>
          <div className="section-tools">
            <button className="btn small" onClick={onWatch} title="The piece being built in the 3D view, step by step">
              <IconPlay width={15} height={15} /> Watch
            </button>
            <button className="btn small" onClick={onManual} disabled={!!manual} title="A PDF with a drawing of every step">
              <IconPrint width={15} height={15} /> {manualLabel(manual)}
            </button>
          </div>
        </div>
        <p className="fine">
          {steps.length} steps, written for this exact design. The 3D view follows the step you open.
        </p>
        {onReview && (
          <div className="review-ask">
            <span>Before you buy the wood, the design team can look the piece over. It takes about half a minute.</span>
            <button className="btn small" onClick={onReview} disabled={reviewBusy}>
              Ask the team
            </button>
          </div>
        )}
        {good.effort && (
          <>
            <p className="effort">
              <b>About {good.effort.work_h} h of work</b>, plus about {good.effort.drying_h} h for the finish to dry.
              <small>{good.effort.note}</small>
            </p>
            <details className="disclose">
              <summary>
                Tools you need
                <span className="disclose-value">{good.effort.tools.length}</span>
              </summary>
              <ul className="tool-list">
                {good.effort.tools.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            </details>
          </>
        )}
      </section>
      <ol className="steps">
        {steps.map((s, i) => {
          const open = i === step;
          return (
            <li key={s.id} className={open ? "open" : i < step ? "done" : ""}>
              <button className="step-head" onClick={() => setStep(i)}>
                <span className="step-n">{i + 1}</span>
                <span className="step-title">{s.title}</span>
              </button>
              {open && (
                <div className="step-body">
                  <p className="step-sum">{s.summary}</p>
                  <CutList step={s} />
                  <ul>
                    {inWords(s).map((it, k) => (
                      <li key={k}>{it}</li>
                    ))}
                  </ul>
                  <DrillPlan step={s} focus={drillFocus} />
                  {s.hardware.length > 0 && (
                    <div className="kv">
                      <span>Hardware</span>
                      <span>{s.hardware.join(" · ")}</span>
                    </div>
                  )}
                  {s.tools.length > 0 && (
                    <div className="kv">
                      <span>Tools</span>
                      <span>{s.tools.join(" · ")}</span>
                    </div>
                  )}
                  <RuleChips rules={s.rules} catalog={catalog} />
                  <div className="step-nav">
                    <button className="btn ghost" disabled={i === 0} onClick={() => setStep(i - 1)}>
                      <IconArrow dir="left" width={16} height={16} /> Back
                    </button>
                    <button className="btn primary" disabled={i === steps.length - 1} onClick={() => setStep(i + 1)}>
                      Next step <IconArrow width={16} height={16} />
                    </button>
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
