import { createPortal } from "react-dom";
import { money } from "../exporters";
import type { CatalogInfo, GoodResult } from "../types";

/** Print layout for the build manual. Only visible when printing (see @media print in styles.css). */
export function PrintManual({
  catalog, good, name, cover, images,
}: {
  catalog: CatalogInfo;
  good: GoodResult;
  name: string;
  cover: string;
  images: string[];
}) {
  const p = good.purchase;
  const d = good.dimensions;
  return createPortal(
    <div className="print-root">
      <section className="print-cover">
        <div className="print-kicker">Build manual</div>
        <h1>{name || good.title}</h1>
        <p className="print-dims">
          {d.length_mm} × {d.width_mm} mm top · {d.height_mm} mm high · seat height {good.seat_height_mm} mm
        </p>
        {cover && <img src={cover} alt="" className="print-hero" />}
        <table className="print-table">
          <tbody>
            {Object.entries(good.materials).map(([role, m]) => (
              <tr key={role}>
                <th>{role[0].toUpperCase() + role.slice(1)}</th>
                <td>
                  Solid {m.species_name.toLowerCase()}, {role === "top" ? `${m.thickness_mm} mm` : `${m.width_mm} × ${m.thickness_mm} mm`} ({m.stock_item})
                </td>
              </tr>
            ))}
            <tr>
              <th>Parts</th>
              <td>{good.parts.map((x) => `${x.label} ${x.name}`).join(", ")}</td>
            </tr>
          </tbody>
        </table>
        <h2>Shopping list · {p.shop}</h2>
        <table className="print-table list">
          <tbody>
            {p.lines.map((l, i) => (
              <tr key={i}>
                <td className="r">{l.qty}×</td>
                <td>
                  {l.name}
                  {l.sku ? <small> · Art. {l.sku}</small> : null}
                </td>
                <td className="r">{l.total !== null ? l.total.toFixed(2) : "–"}</td>
              </tr>
            ))}
            <tr className="sum">
              <td />
              <td>Total (priced items)</td>
              <td className="r">{money(p.totals.total, p.currency)}</td>
            </tr>
          </tbody>
        </table>
        <p className="print-fine">
          Indicative prices from {p.retrieved}; check in store. Automatic safety and ergonomics checks are still
          to come; the project rules {Array.from(new Set(good.steps.flatMap((s) => s.rules))).join(", ")} are built into
          the steps below. Not a certified product.
        </p>
      </section>
      {good.steps.map((s, i) => (
        <section className="print-step" key={s.id}>
          <div className="print-step-head">
            <span className="print-n">{i + 1}</span>
            <h2>{s.title}</h2>
          </div>
          <div className="print-step-grid">
            {images[i] && <img src={images[i]} alt="" />}
            <div>
              <p className="print-sum">{s.summary}</p>
              <ul>
                {s.items.map((it, k) => (
                  <li key={k}>{it}</li>
                ))}
              </ul>
              {s.hardware.length > 0 && (
                <p>
                  <b>Hardware:</b> {s.hardware.join(", ")}
                </p>
              )}
              {s.tools.length > 0 && (
                <p>
                  <b>Tools:</b> {s.tools.join(", ")}
                </p>
              )}
              {s.rules.length > 0 && (
                <p className="print-fine">{s.rules.map((r) => `${r}: ${catalog.rules[r] ?? ""}`).join(" · ")}</p>
              )}
            </div>
          </div>
        </section>
      ))}
    </div>,
    document.body,
  );
}
