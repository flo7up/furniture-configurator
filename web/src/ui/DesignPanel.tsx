import type {
  CatalogInfo, Control, CutoutSpec, DesignResult, DesignSpec, HardwareChoice, OptionInfo, Preset, TopShape,
} from "../types";
import { HandleGlyph, ProductPictogram, StructurePictogram } from "./icons";

export const MARK_COLOURS: Record<string, string> = {
  White: "#f4f4f2", Orange: "#f08a24", Violet: "#8c5cc4", Yellow: "#e9c43a",
  Red: "#d6524a", Green: "#3fa66d", Blue: "#3d7fc8", Brown: "#8a5a36",
};

const TOOL_TIER: Record<string, string> = { T0: "Drill only", T1: "Drill + saw", T2: "Workshop", T3: "Workshop" };

export interface Values {
  option: string;
  size_mark: number | null;
  length_mm: number;
  width_mm: number;
  height_mm: number | null;
  shelves: number | null;
  sit_on: boolean;
  tier: string;
  leg_section_mm: number | null;
  leg_inset_mm: number;
  drawers: number | null;
  fronts: string[] | null;
  species: Record<string, string>;
  prefs: string[];
  top_shape: TopShape | null;
  corner_radius_mm: number | null;
  custom: Record<string, unknown>[];
  cutouts: CutoutSpec[];
  /** Fittings the user picked: joint kind to connection id. */
  hardware: Record<string, string>;
}

export const SHAPE_LABEL: Record<TopShape, string> = {
  rectangle: "Rectangle", rounded: "Rounded", round: "Round", oval: "Oval",
};

/** A small plan view of a top shape. */
function ShapeIcon({ shape }: { shape: TopShape }) {
  const common = { fill: "none", stroke: "currentColor", strokeWidth: 1.6 };
  return (
    <svg viewBox="0 0 24 16" width="22" height="15" aria-hidden>
      {shape === "rectangle" && <rect x="2" y="2" width="20" height="12" rx="0.8" {...common} />}
      {shape === "rounded" && <rect x="2" y="2" width="20" height="12" rx="4" {...common} />}
      {shape === "round" && <circle cx="12" cy="8" r="6.4" {...common} />}
      {shape === "oval" && <ellipse cx="12" cy="8" rx="10" ry="6" {...common} />}
    </svg>
  );
}

/** Parts the design assistant made for this piece and openings it sawed, with a way to take each out. */
function OwnParts({
  values, result, update,
}: {
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const parts = (result?.parts ?? []).filter((p) => p.custom);
  const left = result?.own?.left_out ?? [];
  if (!values.custom.length && !values.cutouts.length) return null;
  const dropPart = (id: string) =>
    update({
      custom: values.custom.filter((c) => c.id !== id),
      cutouts: values.cutouts.filter((c) => c.part !== `x-${id}`),
    });
  const dropCut = (id: string) => update({ cutouts: values.cutouts.filter((c) => c.id !== id) });
  return (
    <section>
      <h3>Made for this design</h3>
      <ul className="own-list">
        {values.custom.map((c) => {
          const id = String(c.id);
          const p = parts.find((x) => x.id === `x-${id}`);
          const out = left.find((d) => d.kind === "part" && d.id === id);
          return (
            <li key={id} className={out ? "left-out" : ""}>
              <span className="own-name">
                {p ? `${p.label} ` : ""}
                {String(c.name)}
              </span>
              <span className="own-sub">
                {p
                  ? `${Math.round(p.length_mm)} × ${Math.round(p.width_mm)} × ${Math.round(p.thickness_mm)} mm, ${p.species_name.toLowerCase()}`
                  : out
                    ? `Left out: ${out.reason}`
                    : ""}
              </span>
              <button className="link" onClick={() => dropPart(id)} aria-label={`Take out ${String(c.name)}`}>
                Take out
              </button>
            </li>
          );
        })}
        {values.cutouts.map((c) => {
          const out = left.find((d) => d.kind === "opening" && d.id === c.id);
          const size = c.shape === "round" ? `Ø ${Math.round(c.length_mm)} mm` : `${Math.round(c.length_mm)} × ${Math.round(c.width_mm ?? c.length_mm)} mm`;
          return (
            <li key={c.id} className={out ? "left-out" : ""}>
              <span className="own-name">{c.label || "Opening"}</span>
              <span className="own-sub">{out ? `Left out: ${out.reason}` : `${size} opening`}</span>
              <button className="link" onClick={() => dropCut(c.id)} aria-label={`Take out ${c.label || c.id}`}>
                Take out
              </button>
            </li>
          );
        })}
      </ul>
      <p className="fine">Designed in the chat. Ask there to change them; they follow the size of the piece.</p>
    </section>
  );
}

/** What the drawers came out as: inside size and how far they open (a travel stop when the piece could tip). */
function DrawerNote({ result }: { result: DesignResult | null }) {
  const m = (id: string) => result?.measurements?.find((x) => x.id === id);
  const inside = m("drawer_inside");
  const travel = m("drawer_travel");
  if (!inside || !travel) return null;
  const stop = travel.note.includes("stop");
  return (
    <p className="field-note">
      Inside {inside.note}. Opens {travel.value_mm} mm
      {stop ? ": a travel stop keeps a child leaning on it from tipping the piece." : " on soft-close runners."}
    </p>
  );
}

/** Handles, hinges, shelf pins, runners: one row of choices for every joint that offers more than one fitting. */
function Fittings({
  catalog, values, list, update,
}: {
  catalog: CatalogInfo;
  values: Values;
  list: HardwareChoice[];
  update: (patch: Partial<DesignSpec>) => void;
}) {
  if (!list.length) return null;
  const pick = (joint: string, id: string | null) => {
    const next = { ...values.hardware };
    if (id === null) delete next[joint];
    else next[joint] = id;
    update({ hardware: next });
  };
  return (
    <section className="fittings">
      <h3>Fittings</h3>
      {list.map((h) => {
        const picked = values.hardware[h.joint];
        const now = picked ?? h.value;
        const current = h.options.find((o) => o.id === now);
        return (
          <div className="field" key={h.joint}>
            <label>
              {h.label}
              {h.count > 1 && <span className="fit-count">{h.count}</span>}
            </label>
            <div className="part-choices fit-choices" role="radiogroup" aria-label={h.label}>
              {h.options.map((o) => {
                const params = catalog.connections[o.id]?.params ?? {};
                const shape = typeof params.shape === "string" ? params.shape : null;
                return (
                  <button
                    key={o.id}
                    role="radio"
                    aria-checked={o.id === now}
                    className={"part-choice" + (o.id === now ? " active" : "")}
                    title={o.blurb}
                    onClick={() => o.id !== now && pick(h.joint, o.id)}
                  >
                    <span className="choice-main">
                      {shape && <HandleGlyph shape={shape} finish={String(params.finish ?? "wood")} />}
                      {o.name}
                    </span>
                  </button>
                );
              })}
            </div>
            {current?.blurb && <p className="field-note">{current.blurb}</p>}
            {picked && (
              <button className="link fit-reset" onClick={() => pick(h.joint, null)}>
                Let the cost level and your settings choose
              </button>
            )}
          </div>
        );
      })}
    </section>
  );
}

/** Build preferences: four switches, then what they changed and what stayed (and why). */
function HowYouBuild({
  catalog, values, result, update,
}: {
  catalog: CatalogInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const prefs = catalog.preferences ?? [];
  if (!prefs.length) return null;
  const on = new Set(values.prefs);
  const report = result?.preferences && result.spec.option === values.option ? result.preferences : null;
  const toggle = (id: string, checked: boolean) => {
    const next = prefs.map((p) => p.id).filter((p) => (p === id ? checked : on.has(p)));
    update({ prefs: next });
  };
  return (
    <section className="how">
      <h3>How you build</h3>
      {prefs.map((p) => (
        <label key={p.id} className="switch">
          <input type="checkbox" checked={on.has(p.id)} onChange={(e) => toggle(p.id, e.target.checked)} />
          <span className="switch-track" aria-hidden />
          <span>
            <b>{p.label}</b>
            <small>{p.help}</small>
          </span>
        </label>
      ))}
      {report && (report.changes.length > 0 || report.kept.length > 0) && (
        <ul className="pref-report" aria-label="What your settings changed">
          {report.changes.map((c) => (
            <li key={"c" + c.joint} className="changed">
              <b>{c.label}:</b> {c.now_name.toLowerCase()} instead of {c.was_name.toLowerCase()}
            </li>
          ))}
          {report.kept.map((k) => (
            <li key={"k" + k.joint} className="kept">
              <b>{k.label} stays:</b> {k.note}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Slider({
  label, value, min, max, step = 10, unit = "mm", onChange, hint,
}: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string;
  onChange: (v: number) => void; hint?: string;
}) {
  return (
    <div className="slider">
      <div className="slider-head">
        <label>{label}</label>
        <div className="num">
          <input
            type="number"
            value={value}
            min={min}
            max={max}
            step={step}
            aria-label={label}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (Number.isFinite(v)) onChange(v);
            }}
            onBlur={(e) => onChange(Math.min(max, Math.max(min, Math.round(Number(e.target.value) / step) * step)))}
          />
          {unit && <span>{unit}</span>}
        </div>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-label={`${label} slider`}
        onChange={(e) => onChange(Number(e.target.value))}
        style={{ ["--p" as string]: `${((value - min) / (max - min)) * 100}%` }}
      />
      <div className="slider-scale">
        <span>{min}</span>
        {hint && <span className="hint">{hint}</span>}
        <span>{max}</span>
      </div>
    </div>
  );
}

function presetMatches(p: Preset, v: Values) {
  return (
    (p.length_mm === undefined || p.length_mm === v.length_mm) &&
    (p.width_mm === undefined || p.width_mm === v.width_mm) &&
    (p.height_mm === undefined || p.height_mm === v.height_mm) &&
    (p.shelves === undefined || p.shelves === v.shelves) &&
    (p.fronts === undefined || p.fronts.join() === alignFronts(v.fronts ?? [], (v.shelves ?? 2) - 1).join())
  );
}

/** One front per compartment, as the server does it: a changed shelf count keeps the bottom end. */
export function alignFronts(fronts: string[], n: number): string[] {
  if (n <= 0) return [];
  const padded = [...Array(Math.max(0, n - fronts.length)).fill("open"), ...fronts];
  return padded.slice(padded.length - n);
}

const FRONT_HINT: Record<string, string> = {
  open: "Open shelves",
  doors: "On cup hinges",
  drawer: "On runners",
  flap_down: "Opens to a small desk",
  flap_up: "Only above a child's reach",
};

/** A front per compartment, drawn as a small elevation of the shelf: top compartment first. */
function Fronts({ option, values, update }: { option: OptionInfo; values: Values; update: (p: Partial<DesignSpec>) => void }) {
  const kinds = option.fronts ?? [];
  const n = (values.shelves ?? 2) - 1;
  const list = alignFronts(values.fronts ?? [], n);
  if (!kinds.length || n <= 0) return null;
  return (
    <section>
      <h3>Fronts</h3>
      <p className="field-note">Top to bottom, one per compartment. The shelves around a front are glued in.</p>
      <ol className="fronts">
        {list.map((f, i) => (
          <li key={i}>
            <span className="fronts-n" aria-hidden>{i + 1}</span>
            <div className="seg fronts-seg" role="radiogroup" aria-label={`Compartment ${i + 1}`}>
              {kinds.map((k) => (
                <button
                  key={k.id}
                  role="radio"
                  aria-checked={f === k.id}
                  className={f === k.id ? "active" : ""}
                  title={FRONT_HINT[k.id] ?? k.label}
                  onClick={() => update({ fronts: list.map((x, j) => (j === i ? k.id : x)), drawer_travel_mm: null })}
                >
                  {k.label}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function presetText(p: Preset) {
  const parts = [p.length_mm, p.width_mm, p.height_mm].filter((x) => x !== undefined);
  return parts.join("×");
}

export function DesignPanel({
  catalog, option, values, result, hardware, update, setOption, setProduct,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  /** The fittings to pick from (the last design of this style that had them). */
  hardware: HardwareChoice[];
  update: (patch: Partial<DesignSpec>) => void;
  setOption: (id: string) => void;
  setProduct: (id: string) => void;
}) {
  const has = (c: Control) => option.controls.includes(c);
  const marks = catalog.size_marks.filter((m) => option.size_marks.includes(m.size_mark));
  const lim = option.limits;
  const product = catalog.products.find((p) => p.id === option.product);
  const styles = catalog.options.filter((o) => o.product === option.product);
  const sections = result?.leg_sections ?? [];
  const measurements = result?.measurements ?? [];
  const label = (k: string) => option.labels[k] ?? k;
  const slab = option.structure.id === "ST-03";
  const shapes = option.shapes ?? [];
  const shape: TopShape = values.top_shape ?? "rectangle";
  const round = shape === "round";
  const roundLim = option.round_limits && option.round_limits.length === 2 ? option.round_limits : null;
  const setShape = (sh: TopShape) => {
    if (sh === "round" && roundLim) {
      const d = Math.min(roundLim[1], Math.max(roundLim[0], values.length_mm));
      update({ top_shape: sh, length_mm: d, width_mm: d });
    } else update({ top_shape: sh });
  };
  const ageTitle = option.product === "desk" ? "Who it is for" : option.product === "bench" ? "Child's age (seat height)" : "Child's age";

  return (
    <div className="panel-body">
      <section>
        <h3>What are you building?</h3>
        <div className="cards products">
          {catalog.products.map((p) => (
            <button
              key={p.id}
              className={"card product" + (p.id === option.product ? " active" : "")}
              onClick={() => setProduct(p.id)}
              aria-pressed={p.id === option.product}
            >
              <ProductPictogram product={p.id} />
              <div className="card-title">{p.name}</div>
            </button>
          ))}
        </div>
        {product && <p className="fine">{product.blurb}.</p>}
      </section>

      {styles.length > 1 && (
        <section>
          <h3>Style</h3>
          <div className="cards two">
            {styles.map((o) => (
              <button
                key={o.id}
                className={"card option" + (o.id === option.id ? " active" : "")}
                onClick={() => setOption(o.id)}
              >
                <StructurePictogram structure={o.structure.id} product={o.product} fronts={o.controls.includes("fronts")} lid={o.lid} />
                <div className="card-title">{o.name}</div>
                <div className="card-sub">{o.tagline}</div>
                <div className="badges">
                  <span className="badge">{TOOL_TIER[o.tool_tier] ?? o.tool_tier}</span>
                  <span className="badge ghost">{o.id}</span>
                </div>
              </button>
            ))}
          </div>
          <p className="fine">
            <b>+</b> {option.pros}. <b>−</b> {option.cons}.
          </p>
        </section>
      )}
      {styles.length === 1 && (
        <section>
          <p className="fine">
            <b>{option.name}:</b> {option.tagline}. <b>+</b> {option.pros}. <b>−</b> {option.cons}.
          </p>
        </section>
      )}

      {has("size_mark") && marks.length > 0 && (
        <section>
          <h3>{ageTitle}</h3>
          <div className="marks">
            {marks.map((m) => {
              const h = option.heights[String(m.size_mark)];
              const age = h?.label || m.age_indication.replace(" years", "");
              return (
                <button
                  key={m.size_mark}
                  className={"mark" + (m.size_mark === values.size_mark ? " active" : "")}
                  onClick={() => update({ size_mark: m.size_mark })}
                  title={`Size mark ${m.size_mark} (${m.colour})`}
                >
                  <span className="dot" style={{ background: MARK_COLOURS[m.colour] ?? "#ccc" }} />
                  <span className="mark-age">{age}</span>
                  <span className="mark-sub">{h?.label ? "" : "yrs"}</span>
                  <span className="mark-h">{h?.height_mm ?? m.table_height_mm} mm</span>
                </button>
              );
            })}
          </div>
          <p className="fine">
            {option.height_from === "seat" ? "Seat" : "Table"} heights follow the EN 1729-1 size marks (from secondary
            sources until the standard is bought)
            {Object.values(option.heights).some((h) => h.label) ? "; the adult desk uses 740 mm (NEN 527)." : "."}
          </p>
        </section>
      )}

      <section>
        <h3>{option.product === "shelf" ? "Size" : `Size of the ${option.surface.label.toLowerCase()}`}</h3>
        {shapes.length > 1 && (
          <div className="field">
            <label>Shape</label>
            <div className="seg shapes-seg">
              {shapes.map((sh) => (
                <button
                  key={sh}
                  className={shape === sh ? "active" : ""}
                  aria-pressed={shape === sh}
                  onClick={() => setShape(sh)}
                >
                  <ShapeIcon shape={sh} />
                  {SHAPE_LABEL[sh]}
                </button>
              ))}
            </div>
          </div>
        )}
        {round && roundLim && (
          <Slider
            label="Diameter"
            value={values.length_mm}
            min={roundLim[0]}
            max={roundLim[1]}
            onChange={(v) => update({ length_mm: v, width_mm: v })}
            hint="the shop cuts a square; you saw the circle"
          />
        )}
        {has("length_mm") && !round && (
          <Slider
            label={label("length_mm")}
            value={values.length_mm}
            min={lim.length_mm[0]}
            max={lim.length_mm[1]}
            onChange={(v) => update({ length_mm: v })}
            hint={option.product === "shelf" ? "shelves span this way" : "grain runs this way"}
          />
        )}
        {has("width_mm") && !round && (
          <Slider
            label={label("width_mm")}
            value={values.width_mm}
            min={lim.width_mm[0]}
            max={lim.width_mm[1]}
            onChange={(v) => update({ width_mm: v })}
          />
        )}
        {shape === "rounded" && (
          <Slider
            label={label("corner_radius_mm")}
            value={values.corner_radius_mm ?? option.defaults.corner_radius_mm ?? 60}
            min={lim.corner_radius_mm?.[0] ?? 20}
            max={Math.max(lim.corner_radius_mm?.[0] ?? 20, Math.min(lim.corner_radius_mm?.[1] ?? 300,
              Math.floor(Math.min(values.length_mm, values.width_mm) / 2)))}
            step={5}
            onChange={(v) => update({ corner_radius_mm: v })}
          />
        )}
        {has("height_mm") && values.height_mm !== null && lim.height_mm && (
          <Slider
            label={label("height_mm")}
            value={values.height_mm}
            min={lim.height_mm[0]}
            max={lim.height_mm[1]}
            onChange={(v) => update({ height_mm: v })}
          />
        )}
        {has("shelves") && values.shelves !== null && lim.shelves && (
          <Slider
            label={label("shelves")}
            value={values.shelves}
            min={lim.shelves[0]}
            max={lim.shelves[1]}
            step={1}
            unit=""
            hint="fixed top and bottom included"
            onChange={(v) => update({ shelves: v })}
          />
        )}
        {option.presets.length > 0 && (
          <div className="presets">
            {option.presets.map((p) => (
              <button
                key={p.label}
                className={"chip" + (presetMatches(p, values) ? " active" : "")}
                onClick={() => {
                  const { label: _l, ...patch } = p;
                  update(patch);
                }}
              >
                {p.label} <span>{presetText(p)}</span>
              </button>
            ))}
          </div>
        )}
      </section>

      {has("fronts") && <Fronts option={option} values={values} update={update} />}

      {has("drawers") && values.drawers !== null && lim.drawers && (
        <section>
          <h3>Drawers</h3>
          <div className="field">
            <div className="seg">
              {Array.from({ length: lim.drawers[1] - lim.drawers[0] + 1 }, (_, k) => lim.drawers[0] + k).map((n) => (
                <button
                  key={n}
                  className={values.drawers === n ? "active" : ""}
                  onClick={() => update({ drawers: n, drawer_travel_mm: null })}
                >
                  {n === 0 ? "None" : n}
                </button>
              ))}
            </div>
            {values.drawers > 0 && <DrawerNote result={result} />}
          </div>
        </section>
      )}

      {(has("leg_section_mm") || has("leg_inset_mm")) && (
        <section>
          <h3>{slab ? "End panels" : "Legs"}</h3>
          {has("leg_section_mm") && sections.length > 0 && (
            <div className="field">
              <label>Leg thickness</label>
              <div className="seg">
                {sections.map((s) => {
                  const actual = result?.materials?.legs?.width_mm ?? null;
                  const active = (values.leg_section_mm ?? actual) === s;
                  return (
                    <button key={s} className={active ? "active" : ""} onClick={() => update({ leg_section_mm: s })}>
                      {s} × {s}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          {has("leg_inset_mm") && (
            <Slider
              label={slab ? "End panel inset from the ends" : "Leg inset from the edge"}
              value={values.leg_inset_mm}
              min={lim.leg_inset_mm?.[0] ?? 0}
              max={lim.leg_inset_mm?.[1] ?? 100}
              step={5}
              onChange={(v) => update({ leg_inset_mm: v })}
            />
          )}
        </section>
      )}

      {has("sit_on") && (
        <section>
          <label className="switch">
            <input type="checkbox" checked={values.sit_on} onChange={(e) => update({ sit_on: e.target.checked })} />
            <span className="switch-track" aria-hidden />
            <span>
              <b>Children may sit on the top</b>
              <small>Also checks it as a seat: sitting down hard on the edge, and joints that may not carry a seat.</small>
            </span>
          </label>
        </section>
      )}

      <Fittings catalog={catalog} values={values} list={hardware} update={update} />

      <OwnParts values={values} result={result} update={update} />

      <HowYouBuild catalog={catalog} values={values} result={result} update={update} />

      {measurements.length > 0 && (
        <section>
          <h3>Key measurements</h3>
          <dl className="measures">
            {measurements.map((m) => (
              <div key={m.id}>
                <dt>{m.label}</dt>
                <dd>
                  {Math.round(m.value_mm)} mm{m.note && <small>{m.note}</small>}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </div>
  );
}
