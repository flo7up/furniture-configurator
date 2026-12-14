import { money } from "../exporters";
import { SPECIES_SWATCH } from "../three/wood";
import { hasModel, type CatalogInfo, type DesignResult, type DesignSpec, type GoodResult, type OptionInfo, type Piece } from "../types";
import { IconCopy, IconDownload, IconTree, IconWarn } from "./icons";

const ROLE_LABEL: Record<string, string> = {
  top: "Top", legs: "Legs", aprons: "Aprons", ends: "End panels", rail: "Rail", sides: "Sides", shelves: "Shelves",
  rails: "Back rails", fronts: "Fronts", drawer_box: "Drawer boxes", drawer_bottoms: "Drawer bottoms",
  runners: "Runner strips", walls: "Front and back walls", bottom: "Bottom", cleats: "Lid strips",
  bearers: "Bearers", rim: "Rim", lid: "Lid", lid_blocks: "Lid blocks", dividers: "Dividers", back: "Back",
  slats: "Slats", ledgers: "Ledger strips", beam: "Centre beam", headboard: "Headboard", plinth: "Plinth",
};
const KIND_LABEL: Record<string, string> = { wood: "Solid wood", hardware: "Hardware", finish: "Finish" };

export function roleLabel(role: string, option: OptionInfo) {
  if (role === "top") return option.surface.label;
  if (role === "rail" && option.family === "seat") return "Stretcher";
  // a role without a name of its own still reads as words: "side_rails" is "Side rails"
  const words = role.replace(/_/g, " ");
  return ROLE_LABEL[role] ?? words[0].toUpperCase() + words.slice(1);
}

/** Scaled drawing of one bought board and the parts cut from it. */
function CutDiagram({ piece }: { piece: Piece }) {
  const [bl, bw] = piece.size_mm;
  if (!bl || !bw || !piece.strips.length) return null;
  const W = 300;
  const scale = W / bl;
  const H = Math.max(18, bw * scale);
  return (
    <svg className="cut-svg" viewBox={`0 0 ${W} ${H}`} width="100%" preserveAspectRatio="xMinYMin meet" role="img"
      aria-label={`Cut plan for ${piece.name}`}>
      <rect x="0" y="0" width={W} height={H} className="cut-board" />
      {piece.strips.flatMap((s) =>
        s.parts.map((p) => {
          const x = p.x * scale;
          const y = p.y * (H / bw);
          const w = p.l * scale;
          const h = p.w * (H / bw);
          return (
            <g key={p.id}>
              <rect x={x} y={y} width={w} height={h} className="cut-piece" />
              {w > 16 && h > 9 && (
                <text x={x + w / 2} y={y + h / 2} dominantBaseline="central" textAnchor="middle" className="cut-label"
                  style={{ fontSize: Math.min(11, h * 0.7) }}>
                  {p.label}
                </text>
              )}
            </g>
          );
        }),
      )}
    </svg>
  );
}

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
  // only the parts this design has: a table without a play tray has no rim or lid to choose wood for
  const built = result && hasModel(result) ? new Set(result.parts.map((p) => p.role)) : null;
  const hasOverrides = Object.keys(overrides).length > 0;
  const chosenThickness = spec.thickness ?? {};
  // boards whose thickness can be chosen: more than one thickness on offer, or one chosen already
  const thicknessRoles = Object.entries(result?.thickness ?? {}).filter(
    ([role, th]) => th.offered.length > 1 || role in chosenThickness,
  );
  const cheapest = Math.min(...tiers.filter((t) => t.ok && t.total !== null).map((t) => t.total!));
  const p = good?.purchase;

  const finishes = catalog.finishes ?? [];
  const finishId = result?.finish?.id ?? spec.finish ?? finishes[0]?.id;
  const finish = finishes.find((f) => f.id === finishId);

  return (
    <div className="panel-body">
      {finishes.length > 1 && (
        <section>
          <h3>Finish</h3>
          <div className="finishes" role="radiogroup" aria-label="Finish">
            {finishes.map((f) => (
              <button
                key={f.id}
                role="radio"
                aria-checked={f.id === finishId}
                className={"finish" + (f.id === finishId ? " active" : "")}
                title={f.label}
                onClick={() => update({ finish: f.id === finishes[0].id ? null : f.id })}
              >
                <span className={"finish-dot" + (f.colour ? "" : " wood")} style={f.colour ? { background: f.colour } : undefined} />
                <span>{f.label.replace("Painted, ", "")}</span>
              </button>
            ))}
          </div>
          {finish && (
            <p className="fine">
              {finish.blurb} <b>+</b> {finish.pros}. <b>−</b> {finish.cons}.
            </p>
          )}
        </section>
      )}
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
                    <span className="price muted">{t.checks_ok ? "n/a" : "fails"}</span>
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
                          <span>{roleLabel(role, option)}</span>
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
                  <div className="reason">
                    {t.reason}
                    {Object.keys(t.materials).length > 0 && (
                      <span className="muted"> · {Array.from(new Set(Object.values(t.materials))).join(", ")}</span>
                    )}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </section>

      <section>
        <h3>Fine-tune the wood</h3>
        <div className="role-grid">
          {Object.keys(option.roles).filter((role) => !built || built.has(role) || role in overrides).map((role) => {
            const tierDefault = good?.materials[role]?.species_name;
            return (
              <div className="field" key={role}>
                <label>{roleLabel(role, option)}</label>
                <select
                  value={overrides[role] ?? ""}
                  onChange={(e) => {
                    const next = { ...overrides };
                    if (e.target.value) next[role] = e.target.value;
                    else delete next[role];
                    update({ species: next });
                  }}
                >
                  <option value="">{tierDefault && !overrides[role] ? `${tierDefault} · cost level` : "As the cost level"}</option>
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

      {thicknessRoles.length > 0 && (
        <section>
          <h3>Board thickness</h3>
          <div className="role-grid">
            {thicknessRoles.map(([role, th]) => (
              <div className="field" key={role}>
                <label>{roleLabel(role, option)}</label>
                <select
                  value={chosenThickness[role] ?? ""}
                  onChange={(e) => {
                    const next = { ...chosenThickness };
                    if (e.target.value) next[role] = Number(e.target.value);
                    else delete next[role];
                    update({ thickness: next });
                  }}
                >
                  <option value="">{chosenThickness[role] === undefined ? `${th.now} mm · as the style has it` : "As the style has it"}</option>
                  {th.offered.map((mm) => (
                    <option key={mm} value={mm}>
                      {mm} mm
                    </option>
                  ))}
                  {th.chosen !== null && !th.offered.includes(th.chosen) && (
                    <option value={th.chosen} disabled>
                      {th.chosen} mm (not sold in this wood)
                    </option>
                  )}
                </select>
              </div>
            ))}
          </div>
          <p className="fine">
            Only thicknesses the shop sells in each wood and size. Screws, drill depths, the checks and the build guide
            follow the board you choose.
          </p>
        </section>
      )}

      {p && good && (
        <>
          <section>
            <div className="section-head">
              <h3>Shopping list</h3>
              <button className="btn small" onClick={onCsv}>
                <IconDownload width={15} height={15} /> CSV
              </button>
            </div>
            {p.shops.length > 1 && (
              <p className="fine">
                From {p.shops.length} shops:{" "}
                {p.shops.map((sh) => `${sh} ${money(p.by_shop[sh] ?? 0, p.currency)}`).join(" · ")}. {p.notes[p.notes.length - 1]}
              </p>
            )}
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
                          {l.shop && l.shop !== p.shop ? <b className="shop-tag"> · {l.shop}</b> : null}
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
              Indicative shelf prices from {p.shops.join(" and ")}, {new Date(p.retrieved).toLocaleDateString()}. Hardware
              comes in whole packs. Check in store before buying.
            </p>
          </section>

          <section>
            <div className="section-head">
              <h3>Cut list for the shop</h3>
              <button className="btn small" onClick={onCopyCuts}>
                <IconCopy width={15} height={15} /> Copy
              </button>
            </div>
            <p className="fine">
              {p.cuts} straight cuts. Hand this to the cutting service; boards are drawn to scale with the grain running
              left to right.
            </p>
            {p.pieces.map((pc, i) => (
              <div className="cut" key={i}>
                <div className="cut-src">{pc.name}</div>
                <CutDiagram piece={pc} />
                <div className="cut-parts">
                  {pc.parts.map((id) => {
                    const part = good.parts.find((x) => x.id === id)!;
                    return (
                      <span key={id} className="cut-part">
                        <b>{part.label}</b>{" "}
                        {pc.strips.length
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
            {p.notes.slice(1).filter((n) => !n.includes("does not stock")).map((n) => (
              <p className="fine warn" key={n}>
                <IconWarn width={14} height={14} /> {n}
              </p>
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
