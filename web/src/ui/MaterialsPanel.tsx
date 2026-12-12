import { money } from "../exporters";
import { SPECIES_SWATCH } from "../three/wood";
import type { CatalogInfo, DesignResult, DesignSpec, GoodResult, OptionInfo } from "../types";
import { IconCopy, IconDownload, IconTree, IconWarn } from "./icons";

const ROLE_LABEL: Record<string, string> = { top: "Top", legs: "Legs", aprons: "Aprons" };
const KIND_LABEL: Record<string, string> = { wood: "Solid wood", hardware: "Hardware", finish: "Finish" };

export function MaterialsPanel({
  catalog, option, result, good, spec, update, onCsv, onCopyCuts,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  result: DesignResult | null;
  good: GoodResult | null;
  spec: DesignSpec;
  update: (patch: Partial<DesignSpec>) => void;
  onCsv: () => void;
  onCopyCuts: () => void;
}) {
  const tiers = result?.tiers ?? [];
  const currentTier = result?.spec.tier;
  const overrides = spec.species ?? {};
  const hasOverrides = Object.keys(overrides).length > 0;
  const cheapest = Math.min(...tiers.filter((t) => t.ok && t.total !== null).map((t) => t.total!));
  const p = good?.purchase;

  return (
    <div className="panel-body">
      <section>
        <h3>Cost levels for this design</h3>
        <p className="fine">Same size and joints, different solid wood. Prices are for the parts list below.</p>
        <div className="tiers">
          {tiers.map((t) => {
            const active = t.id === currentTier && !hasOverrides;
            return (
              <button
                key={t.id}
                className={"card tier" + (active ? " active" : "") + (t.ok ? "" : " off")}
                disabled={!t.ok}
                onClick={() => update({ tier: t.id, species: {} })}
              >
                <div className="tier-head">
                  <span className="card-title">{t.label}</span>
                  {t.ok ? (
                    <span className="price">{money(t.total, p?.currency ?? "CHF")}</span>
                  ) : (
                    <span className="price muted">n/a</span>
                  )}
                </div>
                <div className="card-sub">{t.pitch}</div>
                {t.ok ? (
                  <>
                    <ul className="tier-mats">
                      {Object.entries(t.materials).map(([role, m]) => (
                        <li key={role}>
                          <span
                            className="swatch"
                            style={{ background: SPECIES_SWATCH[speciesFromText(m, catalog)] ?? "#ccc" }}
                          />
                          <span>{ROLE_LABEL[role] ?? role}</span>
                          <span className="muted">{m}</span>
                        </li>
                      ))}
                    </ul>
                    <div className="bar" title="Share of hardwood by volume">
                      <div style={{ width: `${Math.round(t.hardwood_share * 100)}%` }} />
                      <span>
                        <IconTree width={13} height={13} /> {Math.round(t.hardwood_share * 100)}% hardwood
                      </span>
                    </div>
                    {t.fallbacks.map((f) => (
                      <div className="fallback" key={f}>
                        {f}
                      </div>
                    ))}
                    {t.total !== null && t.total > cheapest && (
                      <div className="delta">+{money(t.total - cheapest, p?.currency ?? "CHF")} vs. lowest</div>
                    )}
                  </>
                ) : (
                  <div className="reason">{t.reason}</div>
                )}
              </button>
            );
          })}
        </div>
      </section>

      <section>
        <h3>Fine-tune the wood</h3>
        <div className="role-grid">
          {option.roles.map((role) => {
            const tierDefault = good?.materials[role]?.species_name;
            return (
              <div className="field" key={role}>
                <label>{ROLE_LABEL[role] ?? role}</label>
                <select
                  value={overrides[role] ?? ""}
                  onChange={(e) => {
                    const next = { ...overrides };
                    if (e.target.value) next[role] = e.target.value;
                    else delete next[role];
                    update({ species: next });
                  }}
                >
                  <option value="">{tierDefault && !overrides[role] ? `${tierDefault} (tier)` : "From tier"}</option>
                  {catalog.species.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                      {s.hardwood ? " (hardwood)" : ""}
                    </option>
                  ))}
                </select>
              </div>
            );
          })}
        </div>
        <p className="fine">All parts are solid wood: glued solid-wood panels and planed timber, no plywood or chipboard.</p>
      </section>

      {p && good && (
        <>
          <section>
            <div className="section-head">
              <h3>Shopping list</h3>
              <button className="btn small" onClick={onCsv}>
                <IconDownload width={15} height={15} /> CSV
              </button>
            </div>
            {(["wood", "hardware", "finish"] as const).map((kind) => {
              const lines = p.lines.filter((l) => l.kind === kind);
              if (!lines.length) return null;
              return (
                <div key={kind} className="buy-group">
                  <div className="buy-kind">{KIND_LABEL[kind]}</div>
                  {lines.map((l, i) => (
                    <div className="buy" key={i}>
                      <span className="qty">{l.qty}×</span>
                      <span className="buy-name">
                        {l.url ? (
                          <a href={l.url} target="_blank" rel="noreferrer">
                            {l.name}
                          </a>
                        ) : (
                          l.name
                        )}
                        <small>
                          {l.uses}
                          {l.sku ? ` · Art. ${l.sku}` : ""}
                          {l.note ? ` · ${l.note}` : ""}
                        </small>
                      </span>
                      <span className="buy-price">{l.total !== null ? l.total.toFixed(2) : "–"}</span>
                    </div>
                  ))}
                </div>
              );
            })}
            <div className="buy total">
              <span />
              <span className="buy-name">Total ({p.currency})</span>
              <span className="buy-price">{p.totals.total.toFixed(2)}</span>
            </div>
            {p.unpriced.length > 0 && (
              <p className="fine warn">
                <IconWarn width={14} height={14} /> Not priced yet: {p.unpriced.join(", ")}.
              </p>
            )}
            <p className="fine">
              Indicative shelf prices from {p.shop}, {new Date(p.retrieved).toLocaleDateString()}. Check in store before buying.
            </p>
          </section>

          <section>
            <div className="section-head">
              <h3>Cut list for the shop</h3>
              <button className="btn small" onClick={onCopyCuts}>
                <IconCopy width={15} height={15} /> Copy
              </button>
            </div>
            <p className="fine">{p.cuts} straight cuts. Hand this to the cutting service.</p>
            {p.pieces.map((pc, i) => (
              <div className="cut" key={i}>
                <div className="cut-src">{pc.name}</div>
                <div className="cut-parts">
                  {pc.parts.map((id) => {
                    const part = good.parts.find((x) => x.id === id)!;
                    return (
                      <span key={id} className="cut-part">
                        <b>{part.label}</b>{" "}
                        {part.role === "top"
                          ? `${Math.round(part.length_mm)} × ${Math.round(part.width_mm)}`
                          : Math.round(part.length_mm)}{" "}
                        mm
                      </span>
                    );
                  })}
                  <span className="cut-off">{pc.offcut}</span>
                </div>
              </div>
            ))}
          </section>
        </>
      )}
    </div>
  );
}

function speciesFromText(text: string, catalog: CatalogInfo): string {
  const s = catalog.species.find((x) => text.startsWith(x.name));
  return s?.id ?? "";
}
