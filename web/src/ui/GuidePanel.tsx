import type { CatalogInfo, GoodResult } from "../types";
import { DrillPlan, type RowFocus } from "./DrillPlan";
import { IconArrow, IconPrint } from "./icons";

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
  catalog, good, step, setStep, onPrint, printing, onReview, reviewBusy, drillFocus,
}: {
  catalog: CatalogInfo;
  good: GoodResult;
  step: number;
  setStep: (n: number) => void;
  onPrint: () => void;
  printing: boolean;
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
          <button className="btn small" onClick={onPrint} disabled={printing}>
            <IconPrint width={15} height={15} /> {printing ? "Preparing…" : "Print / PDF"}
          </button>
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
                  <ul>
                    {s.items.map((it, k) => (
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
