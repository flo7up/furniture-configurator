import type { Step } from "../types";

/** What a step says in words only: without the cuts and the shopping that `CutList` shows as tables. */
export const inWords = (s: Step) =>
  s.cuts?.length || s.buys?.length
    ? s.items.slice(s.cuts?.length ?? 0).filter((it) => !it.startsWith("Also buy: "))
    : s.items;

/** The buying step as tables: what is cut from each board, and folded away what else goes in the basket. */
export function CutList({ step }: { step: Step }) {
  const cuts = step.cuts ?? [];
  const buys = step.buys ?? [];
  if (!cuts.length && !buys.length) return null;
  return (
    <>
      {cuts.map((c, i) => (
        <table key={i} className="cut-list">
          <caption>
            {c.board}
            <small>{c.left}</small>
          </caption>
          <tbody>
            {c.parts.map((p) => (
              <tr key={p.marks}>
                <th scope="row">{p.marks}</th>
                <td>{p.count} ×</td>
                <td>{p.size}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
      {buys.length > 0 && (
        <details className="disclose buy-list">
          <summary>
            Fittings, glue and finish
            <span className="disclose-value">{buys.length}</span>
          </summary>
          <table className="cut-list">
            <tbody>
              {buys.map((b, i) => (
                <tr key={i}>
                  <td>{b.qty} ×</td>
                  <td>
                    {b.name}
                    {(b.shop || b.note) && <small>{[b.shop, b.note].filter(Boolean).join(" · ")}</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </>
  );
}
