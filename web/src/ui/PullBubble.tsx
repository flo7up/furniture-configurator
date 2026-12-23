import { forwardRef } from "react";
import { money } from "../exporters";
import type { Pull } from "../pull";
import { StatusIcon } from "./ChecksPanel";

/** Beside a handle while it is pulled: the size, the price and whether the piece passes its checks there. Narrow
 * beside a finger that goes up and down, so that the hand never covers it. */
export const PullBubble = forwardRef<HTMLDivElement, { pull: Pull; touch: boolean }>(function PullBubble({ pull, touch }, ref) {
  const { grip, value, verdict, why, total, delta, currency } = pull;
  const bad = verdict === "fail" || verdict === "error";
  return (
    <div
      className={"pull-bubble" + (bad ? " bad" : "") + (touch && grip.dir[2] !== 0 ? " slim" : "")}
      ref={ref}
      role="status"
      style={{ visibility: "hidden" }}
    >
      <div className="pull-main">
        <span className="pull-title">{grip.title}</span>
        <b>{grip.text(value)}</b>
      </div>
      <div className="pull-facts">
        {verdict === null ? (
          <span className="pull-wait">Checking…</span>
        ) : verdict === "error" ? (
          <span>Can't be built like this</span>
        ) : (
          <>
            <StatusIcon status={verdict} size={14} />
            <span>
              {verdict === "fail" ? `Fails: ${why.slice(0, 2).join(", ").toLowerCase()}` : verdict === "warn" ? "Passes, with notes" : "Checks passed"}
            </span>
          </>
        )}
        {total !== null && (
          <span className="pull-price">
            {money(total, currency)}
            {delta !== null && Math.abs(delta) >= 0.005 && (
              <small>
                {" "}
                {delta > 0 ? "+" : "−"}
                {Math.abs(delta).toFixed(2)}
              </small>
            )}
          </span>
        )}
      </div>
    </div>
  );
});
