import { createPortal } from "react-dom";
import { cutRows, money } from "../exporters";
import type { CatalogInfo, GoodResult, OptionInfo } from "../types";
import { PrintDrillPlan } from "./DrillPlan";
import { roleLabel } from "./MaterialsPanel";

const STATUS_TEXT = { pass: "Pass", warn: "Watch", fail: "Fails", info: "Note" } as const;

/** Print layout for the build manual. Only visible when printing (see @media print in styles.css). */
export function PrintManual({
  catalog, option, good, name, cover, images,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  good: GoodResult;
  name: string;
  cover: string;
  images: string[];
}) {
  const p = good.purchase;
  const d = good.dimensions;
  const dimsLine =
    option.family === "carcass"
      ? `${d.length_mm} mm wide · ${d.width_mm} mm deep · ${d.height_mm} mm high`
      : option.family === "bed"
        ? `For a ${good.spec.length_mm} × ${good.spec.width_mm} mm mattress · ${d.length_mm} × ${d.width_mm} mm outside · ${d.height_mm} mm high`
        : `${d.length_mm} × ${d.width_mm} mm ${option.surface.label.toLowerCase()} · ${d.height_mm} mm high`;
  const extra = good.measurements.filter((m) => !["height", "table_height"].includes(m.id) || option.family === "seat");
  const multiShop = p.shops.length > 1;
  return createPortal(
    <div className="print-root">
      <section className="print-cover">
        <div className="print-kicker">Build manual · {good.title}</div>
        <h1>{name || good.title}</h1>
        <p className="print-dims">{dimsLine}</p>
        {cover && <img src={cover} alt="" className="print-hero" />}
        <table className="print-table">
          <tbody>
            {Object.entries(good.materials).map(([role, m]) => (
              <tr key={role}>
                <th>{roleLabel(role, option)}</th>
                <td>
                  Solid {m.species_name.toLowerCase()}, {m.width_mm >= 150 ? `${m.thickness_mm} mm` : `${m.width_mm} × ${m.thickness_mm} mm`} ({m.stock_item})
                </td>
              </tr>
            ))}
            {extra.map((m) => (
              <tr key={m.id}>
                <th>{m.label}</th>
                <td>
                  {Math.round(m.value_mm)} mm{m.note ? ` (${m.note})` : ""}
                </td>
              </tr>
            ))}
            {good.finish && (
              <tr>
                <th>Finish</th>
                <td>{good.finish.label}</td>
              </tr>
            )}
            {good.effort && (
              <>
                <tr>
                  <th>Time</th>
                  <td>
                    About {good.effort.work_h} h of work, plus about {good.effort.drying_h} h of drying. {good.effort.note}
                  </td>
                </tr>
                <tr>
                  <th>Tools</th>
                  <td>{good.effort.tools.join(", ")}</td>
                </tr>
              </>
            )}
            <tr>
              <th>Parts</th>
              <td>{good.parts.map((x) => `${x.label} ${x.name}`).join(", ")}</td>
            </tr>
          </tbody>
        </table>
        <h2>Shopping list · {p.shops.join(" + ") || p.shop}</h2>
        <table className="print-table list">
          <tbody>
            {p.lines.map((l, i) => (
              <tr key={i}>
                <td className="r">{l.qty}×</td>
                <td>
                  {l.name}
                  {l.sku ? <small> · Art. {l.sku}</small> : null}
                  {multiShop ? <small> · {l.shop}</small> : null}
                </td>
                <td className="r">{l.total !== null ? l.total.toFixed(2) : "–"}</td>
              </tr>
            ))}
            {multiShop &&
              Object.entries(p.by_shop).map(([shop, t]) => (
                <tr key={shop}>
                  <td />
                  <td>Subtotal {shop}</td>
                  <td className="r">{t.toFixed(2)}</td>
                </tr>
              ))}
            <tr className="sum">
              <td />
              <td>Total (priced items)</td>
              <td className="r">{money(p.totals.total, p.currency)}</td>
            </tr>
          </tbody>
        </table>
        <p className="print-fine">Indicative prices from {p.retrieved}; check in store.</p>
      </section>

      <section className="print-step">
        <h2>Cut list</h2>
        <table className="print-table list">
          <tbody>
            {cutRows(good).map((row, i) => (
              <tr key={i}>
                <th>{row.piece}</th>
                <td>
                  {row.cuts.map((c, k) => (
                    <div key={k}>{c}</div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <h2>Checked against project rules</h2>
        <table className="print-table checks-print">
          <tbody>
            {good.checks.map((c) => (
              <tr key={c.rule + c.title}>
                <th>{c.title}</th>
                <td className={"st " + c.status}>{STATUS_TEXT[c.status]}</td>
                <td>
                  {c.summary}
                  {c.status === "warn" && c.fix ? ` ${c.fix}` : ""}
                  {c.rule && <small> · {c.rule}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="print-fine">
          Simple hand calculations and the project's child-safety rules; not tested to a standard. Not a certified
          product.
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
              <PrintDrillPlan step={s} />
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
