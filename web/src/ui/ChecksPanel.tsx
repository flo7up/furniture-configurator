import type { CatalogInfo, CheckResult, CheckStatus, DesignResult } from "../types";
import { IconCheck, IconCross, IconInfo, IconShield, IconWarn } from "./icons";

const STATUS_LABEL: Record<CheckStatus, string> = { pass: "Pass", warn: "Watch", fail: "Fails", info: "Note" };

export function StatusIcon({ status, size = 16 }: { status: CheckStatus; size?: number }) {
  const p = { width: size, height: size };
  if (status === "pass") return <IconCheck {...p} />;
  if (status === "warn") return <IconWarn {...p} />;
  if (status === "fail") return <IconCross {...p} />;
  return <IconInfo {...p} />;
}

export function checkCounts(checks: CheckResult[]) {
  const c = { pass: 0, warn: 0, fail: 0, info: 0 } as Record<CheckStatus, number>;
  for (const x of checks) c[x.status]++;
  return c;
}

/** One-line verdict for the stage summary and the tab badge. */
export function checkVerdict(checks: CheckResult[]): { status: CheckStatus; text: string } {
  const c = checkCounts(checks);
  if (c.fail) return { status: "fail", text: `${c.fail} check${c.fail > 1 ? "s" : ""} fail${c.fail > 1 ? "" : "s"}` };
  const n = c.pass + c.warn;
  if (c.warn) return { status: "warn", text: `${n} checks passed, ${c.warn} to watch` };
  return { status: "pass", text: `${n} checks passed` };
}

export function ChecksPanel({
  catalog, result, focus, setFocus,
}: {
  catalog: CatalogInfo;
  result: DesignResult | null;
  focus: string | null;
  setFocus: (rule: string | null) => void;
}) {
  const checks = result?.checks ?? [];
  if (!checks.length) {
    return (
      <div className="panel-body">
        <p className="fine">{result && !result.ok ? "The design can't be built from the shop's parts, so it can't be checked yet." : "Checking…"}</p>
      </div>
    );
  }
  const v = checkVerdict(checks);
  return (
    <div className="panel-body">
      <section>
        <div className={"verdict " + v.status}>
          <IconShield width={22} height={22} />
          <div>
            <b>{v.status === "fail" ? "This design fails a check" : "Checked against project rules"}</b>
            <span>{v.text}</span>
          </div>
        </div>
        <p className="fine">
          Simple hand calculations with realistic loads (a 95th-percentile user of this size, or books on a shelf),
          plus the project's child-safety rules. {v.status === "fail" ? "Until every check passes there is no shopping list or build guide." : ""}
        </p>
      </section>
      <ul className="checks">
        {checks.map((c) => {
          const open = focus === c.rule + c.title;
          return (
            <li key={c.rule + c.title} className={"check " + c.status + (open ? " open" : "")}>
              <button className="check-head" onClick={() => setFocus(open ? null : c.rule + c.title)}>
                <span className={"check-icon " + c.status}>
                  <StatusIcon status={c.status} />
                </span>
                <span className="check-title">{c.title}</span>
                {c.measured && <span className="check-measured">{c.measured}</span>}
                <span className={"check-status " + c.status}>{STATUS_LABEL[c.status]}</span>
              </button>
              <div className="check-body">
                <p>{c.summary}</p>
                {c.fix && (
                  <p className="check-fix">
                    <b>How to fix:</b> {c.fix}
                  </p>
                )}
                {open && (
                  <div className="check-more">
                    {c.limit && (
                      <div className="kv">
                        <span>Limit</span>
                        <span>{c.limit}</span>
                      </div>
                    )}
                    {c.rule && (
                      <div className="kv">
                        <span>Rule</span>
                        <span title={catalog.rules[c.rule] ?? ""}>
                          {c.rule} · {catalog.rules[c.rule] ?? ""}
                        </span>
                      </div>
                    )}
                    {(c.basis || c.source) && (
                      <div className="kv">
                        <span>Basis</span>
                        <span>
                          {c.basis === "project" ? "Project value" : c.basis === "secondary" ? "Published source" : c.basis}
                          {c.source ? ` · ${c.source}` : ""}
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="fine">
        Checked against project rules, not tested to a standard. Not a certified product. Values marked "project value"
        are set by this project until the standards are bought and a first build is measured.
      </p>
    </div>
  );
}
