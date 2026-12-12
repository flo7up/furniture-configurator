import type { CatalogInfo, DesignResult, DesignSpec, OptionInfo } from "../types";
import { TablePictogram } from "./icons";

export const MARK_COLOURS: Record<string, string> = {
  White: "#f4f4f2", Orange: "#f08a24", Violet: "#8c5cc4", Yellow: "#e9c43a",
  Red: "#d6524a", Green: "#3fa66d", Blue: "#3d7fc8", Brown: "#8a5a36",
};

const TOOL_TIER: Record<string, string> = { T0: "Drill only", T1: "Drill + saw", T2: "Workshop", T3: "Workshop" };

export interface Values {
  option: string;
  size_mark: number;
  length_mm: number;
  width_mm: number;
  tier: string;
  leg_section_mm: number | null;
  leg_inset_mm: number;
  species: Record<string, string>;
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
            onChange={(e) => {
              const v = Number(e.target.value);
              if (Number.isFinite(v)) onChange(v);
            }}
            onBlur={(e) => onChange(Math.min(max, Math.max(min, Math.round(Number(e.target.value) / step) * step)))}
          />
          <span>{unit}</span>
        </div>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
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

export function DesignPanel({
  catalog, option, values, result, update, setOption,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
  setOption: (id: string) => void;
}) {
  const marks = catalog.size_marks.filter((m) => option.size_marks.includes(m.size_mark));
  const lim = option.limits;
  const presets = [
    { label: "Compact", l: 600, w: 450 },
    { label: "Standard", l: 800, w: 600 },
    { label: "Long", l: 1000, w: 600 },
    { label: "Large", l: 1200, w: 700 },
  ].filter((p) => p.l >= lim.length_mm[0] && p.l <= lim.length_mm[1] && p.w >= lim.width_mm[0] && p.w <= lim.width_mm[1]);
  const sections = result?.leg_sections ?? [];
  const measurements = result?.ok ? result.measurements ?? [] : [];

  return (
    <div className="panel-body">
      <section>
        <h3>Style</h3>
        <div className="cards two">
          {catalog.options.map((o) => (
            <button
              key={o.id}
              className={"card option" + (o.id === option.id ? " active" : "")}
              onClick={() => setOption(o.id)}
            >
              <TablePictogram structure={o.structure.id} />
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

      <section>
        <h3>Child's age</h3>
        <div className="marks">
          {marks.map((m) => (
            <button
              key={m.size_mark}
              className={"mark" + (m.size_mark === values.size_mark ? " active" : "")}
              onClick={() => update({ size_mark: m.size_mark })}
              title={`Size mark ${m.size_mark} (${m.colour})`}
            >
              <span className="dot" style={{ background: MARK_COLOURS[m.colour] ?? "#ccc" }} />
              <span className="mark-age">{m.age_indication.replace(" years", "")}</span>
              <span className="mark-sub">yrs</span>
              <span className="mark-h">{m.table_height_mm} mm</span>
            </button>
          ))}
        </div>
        <p className="fine">
          Table and seat heights follow the EN 1729-1 size marks (from secondary sources until the standard is bought).
        </p>
      </section>

      <section>
        <h3>Size of the top</h3>
        <Slider
          label="Length"
          value={values.length_mm}
          min={lim.length_mm[0]}
          max={lim.length_mm[1]}
          onChange={(v) => update({ length_mm: v })}
          hint="grain runs this way"
        />
        <Slider
          label="Depth"
          value={values.width_mm}
          min={lim.width_mm[0]}
          max={lim.width_mm[1]}
          onChange={(v) => update({ width_mm: v })}
        />
        <div className="presets">
          {presets.map((p) => (
            <button
              key={p.label}
              className={"chip" + (p.l === values.length_mm && p.w === values.width_mm ? " active" : "")}
              onClick={() => update({ length_mm: p.l, width_mm: p.w })}
            >
              {p.label} <span>{p.l}×{p.w}</span>
            </button>
          ))}
        </div>
      </section>

      <section>
        <h3>Legs</h3>
        {sections.length > 0 && (
          <div className="field">
            <label>Leg thickness</label>
            <div className="seg">
              {sections.map((s) => {
                const actual = result?.ok ? result.materials?.legs?.width_mm : null;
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
        <Slider
          label="Leg inset from the edge"
          value={values.leg_inset_mm}
          min={lim.leg_inset_mm?.[0] ?? 0}
          max={lim.leg_inset_mm?.[1] ?? 100}
          step={5}
          onChange={(v) => update({ leg_inset_mm: v })}
        />
      </section>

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
