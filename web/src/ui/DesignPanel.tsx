import { useRef, useState } from "react";
import type {
  CatalogInfo, Control, CutoutSpec, DesignResult, DesignSpec, DrawerAlign, DrawerBank, DrawerInsert, DrawerSide,
  HardwareChoice, Layout,
  OptionInfo, Preset, ProsCons, TopShape, TrayKind,
} from "../types";
import { freeHeight } from "../types";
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
  /** Carcass columns; null where the style has one fixed column. */
  columns: number | null;
  /** Behind doors, laid out like fronts. */
  inside: string[] | null;
  headboard: boolean | null;
  finish: string | null;
  drawer_width_mm: number | null;
  drawer_height_mm: number | null;
  drawer_align: DrawerAlign | null;
  drawer_insert: DrawerInsert | null;
  drawer_depth_mm: number | null;
  drawer_banks: DrawerBank[];
  compartments_mm: number[] | null;
  /** The play tray; null where the style has none. */
  tray: TrayKind | null;
  tray_compartments: number | null;
  rim_height_mm: number | null;
  species: Record<string, string>;
  thickness: Record<string, number>;
  prefs: string[];
  top_shape: TopShape | null;
  corner_radius_mm: number | null;
  custom: Record<string, unknown>[];
  cutouts: CutoutSpec[];
  /** Fittings the user picked: joint kind to connection id. */
  hardware: Record<string, string>;
  /** Wall shelves: the wall, the lowest edge above the floor, the fixings (null: the fewest that pass), the load. */
  wall: string | null;
  mount_height_mm: number | null;
  supports: number | null;
  shelf_load: string | null;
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

/** What speaks for and against one choice, on one quiet line. */
export function ProsConsLine({ item }: { item?: ProsCons | null }) {
  if (!item || (!item.pros && !item.cons)) return null;
  return (
    <p className="pc-line">
      {item.pros && (
        <span className="pc-pro">
          <b aria-label="For">+</b> {item.pros}
        </span>
      )}
      {item.cons && (
        <span className="pc-con">
          <b aria-label="Against">−</b> {item.cons}
        </span>
      )}
    </p>
  );
}

/** Every choice side by side, folded away until asked for. */
function Compare({ items, active, title = "Compare" }: {
  items: ({ id: string; name: string } & ProsCons)[];
  active: string;
  title?: string;
}) {
  if (!items.some((i) => i.pros || i.cons)) return null;
  return (
    <details className="disclose compare">
      <summary>{title}</summary>
      <ul>
        {items.map((i) => (
          <li key={i.id} className={i.id === active ? "current" : ""}>
            <b>{i.name}</b>
            <ProsConsLine item={i} />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The last layout the server reported for this style: the controls keep their ranges while a change fails. */
function useLayout(result: DesignResult | null, option: string): Layout {
  const last = useRef<{ option: string; layout: Layout } | null>(null);
  if (result?.layout && result.spec.option === option) last.current = { option, layout: result.layout };
  return last.current && last.current.option === option ? last.current.layout : {};
}

/** Drawers under a table's or desk's top: how many, then (folded away) their size, position and dividers. */
function Drawers({
  catalog, option, values, result, update,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const lim = option.limits;
  const layout = useLayout(result, option.id);
  const n = values.drawers ?? 0;
  const aligns = (catalog.drawers?.aligns ?? []).filter((a) => n >= (a.min_drawers ?? 1));
  const inserts = catalog.drawers?.inserts ?? [];
  const wRange = layout.drawer_width_mm && layout.drawer_width_mm[1] > 0 ? layout.drawer_width_mm : lim.drawer_width_mm;
  const hRange = layout.drawer_height_mm ?? lim.drawer_height_mm;
  const width = values.drawer_width_mm ?? layout.front_width_mm ?? wRange?.[1] ?? 0;
  const height = values.drawer_height_mm ?? layout.front_height_mm ?? hRange?.[0] ?? 0;
  const align = values.drawer_align ?? "center";
  const insert = values.drawer_insert ?? "none";
  const front = layout.sides?.front;
  const depthRange = front && front.depth_range_mm[1] - front.depth_range_mm[0] >= MIN_DEPTH_SPAN ? front.depth_range_mm : null;
  const depth = values.drawer_depth_mm ?? front?.depth_mm ?? depthRange?.[1] ?? 0;
  const others = values.drawer_banks;
  const anyDrawer = n > 0 || others.length > 0;
  const setCount = (k: number) =>
    update({
      drawers: k, drawer_travel_mm: null, drawer_width_mm: null, drawer_depth_mm: null,
      drawer_align: k < 2 && values.drawer_align === "sides" ? null : values.drawer_align,
    });
  return (
    <section>
      <h3>Drawers</h3>
      <div className="field">
        {others.length > 0 && <label>Front</label>}
        <div className="seg">
          {Array.from({ length: lim.drawers[1] - lim.drawers[0] + 1 }, (_, k) => lim.drawers[0] + k).map((k) => (
            <button key={k} className={n === k ? "active" : ""} onClick={() => setCount(k)}>
              {k === 0 ? "None" : k}
            </button>
          ))}
        </div>
        {anyDrawer && <DrawerNote result={result} />}
      </div>
      {n > 0 && (
        <details className="disclose">
          <summary>
            Size and position
            <span className="disclose-value">
              {Math.round(width)} × {Math.round(height)} mm, {(aligns.find((a) => a.id === align)?.label ?? align).toLowerCase()}
            </span>
          </summary>
          {wRange && (
            <Slider
              label="Front width"
              value={Math.round(width)}
              min={wRange[0]}
              max={Math.max(wRange[0], wRange[1])}
              step={2}
              onChange={(v) => update({ drawer_width_mm: v, drawer_travel_mm: null })}
              hint={values.drawer_width_mm !== null ? undefined : align === "sides" ? "leaves the middle free for knees" : "as wide as fits"}
            />
          )}
          {hRange && (
            <Slider
              label="Front height"
              value={Math.round(height)}
              min={hRange[0]}
              max={Math.max(hRange[0], hRange[1])}
              step={5}
              onChange={(v) => update({ drawer_height_mm: v, drawer_travel_mm: null })}
              hint={height > hRange[0] ? "hangs below the aprons" : "as high as the aprons"}
            />
          )}
          {aligns.length > 1 && (
            <div className="field">
              <label>Position</label>
              <div className="seg" role="radiogroup" aria-label="Drawer position">
                {aligns.map((a) => (
                  <button
                    key={a.id}
                    role="radio"
                    aria-checked={align === a.id}
                    className={align === a.id ? "active" : ""}
                    onClick={() => update({ drawer_align: a.id === "center" ? null : a.id, drawer_travel_mm: null })}
                  >
                    {a.label}
                  </button>
                ))}
              </div>
              <ProsConsLine item={aligns.find((a) => a.id === align)} />
            </div>
          )}
          {depthRange && has(option, "drawer_depth_mm") && (
            <Slider
              label="Depth"
              value={Math.round(depth)}
              min={depthRange[0]}
              max={depthRange[1]}
              step={5}
              onChange={(v) => update({ drawer_depth_mm: v, drawer_travel_mm: null })}
              hint={values.drawer_depth_mm !== null ? undefined
                : others.some((b) => b.side === "back") ? "half way: the back drawers take the rest" : "as deep as fits"}
            />
          )}
          {(values.drawer_width_mm !== null || values.drawer_height_mm !== null || values.drawer_align !== null
            || values.drawer_depth_mm !== null) && (
            <button
              className="link fit-reset"
              onClick={() => update({
                drawer_width_mm: null, drawer_height_mm: null, drawer_align: null, drawer_depth_mm: null,
                drawer_travel_mm: null,
              })}
            >
              Back to as wide and deep as fits, as high as the aprons, centred
            </button>
          )}
        </details>
      )}
      {has(option, "drawer_banks") && (
        <OtherSides catalog={catalog} option={option} values={values} layout={layout} update={update} />
      )}
      {anyDrawer && has(option, "drawer_insert") && (
        <DividerChoice inserts={inserts} insert={insert} update={update} />
      )}
    </section>
  );
}

const OTHER_SIDES: DrawerSide[] = ["back", "left", "right"];
/** A depth slider is offered only when the drawers could take at least this much more or less room (mm). */
const MIN_DEPTH_SPAN = 20;
/** On an end, left and right (as seen from the front) mean towards the front and towards the back. */
const END_ALIGN: Partial<Record<DrawerAlign, string>> = { left: "Towards the front", right: "Towards the back" };

/** Drawers opening from the back and the ends of the frame, folded away: per side how many, where they sit,
 * how wide and how deep. Drawers from opposite sides meet in the middle (a rail or shared bearers). */
function OtherSides({
  catalog, option, values, layout, update,
}: {
  catalog: CatalogInfo;
  option: OptionInfo;
  values: Values;
  layout: Layout;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const banks = values.drawer_banks;
  const infos = catalog.drawers?.sides ?? [];
  const max = option.limits.drawers?.[1] ?? 3;
  const name = (side: DrawerSide) => infos.find((i) => i.id === side)?.label ?? side;
  const set = (side: DrawerSide, change: Partial<DrawerBank> | null) => {
    const mine = banks.find((b) => b.side === side);
    const rest = banks.filter((b) => b.side !== side);
    const next = change === null ? rest : [...rest, { ...(mine ?? { side, count: 1 }), ...change }];
    next.sort((a, b) => OTHER_SIDES.indexOf(a.side) - OTHER_SIDES.indexOf(b.side));
    update({ drawer_banks: next, drawer_travel_mm: null });
  };
  const summary = banks.length
    ? banks.map((b) => `${b.count} ${name(b.side).toLowerCase()}`).join(", ")
    : "front only";
  return (
    <details className="disclose" data-testid="drawer-sides">
      <summary>
        Back and ends
        <span className="disclose-value">{summary}</span>
      </summary>
      {OTHER_SIDES.map((side) => {
        const bank = banks.find((b) => b.side === side);
        const n = bank?.count ?? 0;
        const lay = layout.sides?.[side];
        const end = side !== "back";
        const aligns = (catalog.drawers?.aligns ?? []).filter((a) => n >= (a.min_drawers ?? 1));
        const align = bank?.align ?? "center";
        const wr = lay && lay.drawer_width_mm[1] > lay.drawer_width_mm[0] ? lay.drawer_width_mm : null;
        const dr = lay && lay.depth_range_mm[1] - lay.depth_range_mm[0] >= MIN_DEPTH_SPAN ? lay.depth_range_mm : null;
        return (
          <div className="field side-drawers" key={side}>
            <label>{name(side)}</label>
            <div className="seg" role="radiogroup" aria-label={`Drawers, ${name(side).toLowerCase()}`}>
              {Array.from({ length: max + 1 }, (_, k) => k).map((k) => (
                <button
                  key={k}
                  role="radio"
                  aria-checked={n === k}
                  className={n === k ? "active" : ""}
                  onClick={() => set(side, k === 0 ? null : {
                    count: k, width_mm: null, align: k < 2 && bank?.align === "sides" ? null : (bank?.align ?? null),
                  })}
                >
                  {k === 0 ? "None" : k}
                </button>
              ))}
            </div>
            {bank && aligns.length > 1 && (
              <div className="seg seg-sub" role="radiogroup" aria-label={`Position, ${name(side).toLowerCase()}`}>
                {aligns.map((a) => (
                  <button
                    key={a.id}
                    role="radio"
                    aria-checked={align === a.id}
                    className={align === a.id ? "active" : ""}
                    onClick={() => set(side, { align: a.id === "center" ? null : a.id })}
                  >
                    {(end && END_ALIGN[a.id]) || a.label}
                  </button>
                ))}
              </div>
            )}
            {bank && wr && (
              <Slider
                label="Front width"
                value={Math.round(bank.width_mm ?? lay?.front_width_mm ?? wr[1])}
                min={wr[0]}
                max={wr[1]}
                step={2}
                onChange={(v) => set(side, { width_mm: v })}
                hint={bank.width_mm ? undefined : "as wide as fits"}
              />
            )}
            {bank && dr && (
              <Slider
                label="Depth"
                value={Math.round(bank.depth_mm ?? lay?.depth_mm ?? dr[1])}
                min={dr[0]}
                max={dr[1]}
                step={5}
                onChange={(v) => set(side, { depth_mm: v })}
                hint={bank.depth_mm ? undefined : "as deep as fits"}
              />
            )}
            {bank && <ProsConsLine item={infos.find((i) => i.id === side)} />}
          </div>
        );
      })}
    </details>
  );
}

function has(option: OptionInfo, c: Control) {
  return option.controls.includes(c);
}

/** Loose dividers in every drawer, folded away. */
function DividerChoice({ inserts, insert, update }: {
  inserts: NonNullable<CatalogInfo["drawers"]>["inserts"];
  insert: DrawerInsert;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  if (!inserts.length) return null;
  const now = inserts.find((i) => i.id === insert);
  return (
    <details className="disclose">
      <summary>
        Dividers
        <span className="disclose-value">{insert === "none" ? "none" : `${now?.label} compartments`}</span>
      </summary>
      <div className="field">
        <div className="seg" role="radiogroup" aria-label="Drawer dividers">
          {inserts.map((i) => (
            <button
              key={i.id}
              role="radio"
              aria-checked={insert === i.id}
              className={insert === i.id ? "active" : ""}
              onClick={() => update({ drawer_insert: i.id === "none" ? null : i.id })}
            >
              <InsertGlyph id={i.id} /> {i.label}
            </button>
          ))}
        </div>
        <ProsConsLine item={now} />
        <p className="fine">Loose plywood dividers in every drawer; they lift out for cleaning.</p>
      </div>
    </details>
  );
}

/** A drawer seen from above with its dividers. */
function InsertGlyph({ id }: { id: DrawerInsert }) {
  const along = { none: 0, two: 1, three: 2, grid: 2 }[id];
  const across = id === "grid" ? 1 : 0;
  const s = { fill: "none", stroke: "currentColor", strokeWidth: 1.4 };
  return (
    <svg viewBox="0 0 20 14" width="18" height="13" aria-hidden>
      <rect x="1" y="1" width="18" height="12" rx="1.5" {...s} />
      {Array.from({ length: along }, (_, k) => {
        const x = 1 + (18 * (k + 1)) / (along + 1);
        return <line key={"a" + k} x1={x} y1={1} x2={x} y2={13} {...s} />;
      })}
      {across > 0 && <line x1={1} y1={7} x2={19} y2={7} {...s} />}
    </svg>
  );
}

/** A play tray on a table top: plain, a rim, or a rim with a lid in two halves; compartments and the rim height
 * folded away. */
function PlayTop({ option, values, result, update }: {
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const tray = option.tray;
  const layout = useLayout(result, option.id);
  if (!tray || values.tray === null) return null;
  const kind = values.tray;
  const now = tray.kinds.find((k) => k.id === kind);
  const [lo, hi] = option.limits.tray_compartments ?? [0, 6];
  const most = Math.min(hi, layout.tray_compartments_max ?? hi);
  const n = values.tray_compartments ?? 0;
  const rim = values.rim_height_mm ?? tray.rim_heights_mm[0];
  const straight = (values.top_shape ?? "rectangle") === "rectangle";
  // the rim is cut from straight strips: a rim on a rounded or round top makes it rectangular again
  const pick = (id: TrayKind) =>
    update(id === "none" || straight ? { tray: id } : { tray: id, top_shape: "rectangle", corner_radius_mm: null });
  return (
    <section>
      <h3>Play top</h3>
      <div className="field">
        <div className="seg" role="radiogroup" aria-label="Play top">
          {tray.kinds.map((k) => (
            <button
              key={k.id}
              role="radio"
              aria-checked={kind === k.id}
              className={kind === k.id ? "active" : ""}
              onClick={() => pick(k.id)}
            >
              <TrayGlyph id={k.id} /> {k.label}
            </button>
          ))}
        </div>
        <ProsConsLine item={now} />
        {kind === "none" && !straight && (
          <p className="fine">A rim makes the top rectangular again: it is cut from straight strips.</p>
        )}
        {kind === "lid" && <LidNote option={option} values={values} result={result} />}
      </div>
      {kind !== "none" && (
        <details className="disclose">
          <summary>
            Compartments and rim
            <span className="disclose-value">
              {n === 0 ? "no compartments" : `${n} compartment${n > 1 ? "s" : ""}`}, rim {rim} mm
            </span>
          </summary>
          <div className="field">
            <label>Compartments at the ends</label>
            <div className="seg" role="radiogroup" aria-label="Compartments">
              {Array.from({ length: hi - lo + 1 }, (_, k) => lo + k).map((k) => (
                <button
                  key={k}
                  role="radio"
                  aria-checked={n === k}
                  className={n === k ? "active" : ""}
                  disabled={k > most && k !== n}
                  title={k > most ? "Leaves too little room to play on this top" : undefined}
                  onClick={() => update({ tray_compartments: k })}
                >
                  {k === 0 ? "None" : k}
                </button>
              ))}
            </div>
            <p className="fine">
              For crayons, puzzle pieces and small toys, split between the two ends; the middle stays free to play.
            </p>
          </div>
          {tray.rim_heights_mm.length > 1 && (
            <div className="field">
              <label>Rim height</label>
              <div className="seg" role="radiogroup" aria-label="Rim height">
                {tray.rim_heights_mm.map((h) => (
                  <button
                    key={h}
                    role="radio"
                    aria-checked={rim === h}
                    className={rim === h ? "active" : ""}
                    onClick={() => update({ rim_height_mm: h })}
                  >
                    {h} mm
                  </button>
                ))}
                {!tray.rim_heights_mm.includes(rim) && (
                  // a rim of its own, set by clicking a rim strip in the 3D view
                  <button role="radio" aria-checked className="active" title="Your own rim height">
                    {rim} mm
                  </button>
                )}
              </div>
              <p className="fine">A higher rim keeps marbles in and makes deeper compartments; the lid then sits higher.</p>
            </div>
          )}
        </details>
      )}
    </section>
  );
}

/** Where the play surface and the lid top end up: the table is built lower, so they sit either side of the
 * table height for the child's age. */
function LidNote({ option, values, result }: { option: OptionInfo; values: Values; result: DesignResult | null }) {
  const m = (id: string) => result?.measurements?.find((x) => x.id === id);
  const surface = m("table_height");
  const lid = m("lid_height");
  if (!surface || !lid) return null;
  // a table height of its own, else the age group's
  const own = freeHeight(option) && values.height_mm !== null ? values.height_mm : undefined;
  const table = own ?? (values.size_mark !== null ? option.heights[String(values.size_mark)]?.table_height_mm : undefined);
  return (
    <p className="field-note">
      Play surface at {Math.round(surface.value_mm)} mm, lid top at {Math.round(lid.value_mm)} mm
      {table ? `: either side of the ${table} mm table height${own ? "" : " for this age"}.` : "."}
    </p>
  );
}

/** A table top seen from the side: plain, with a rim, with a rim and a lid in two halves. */
function TrayGlyph({ id }: { id: TrayKind }) {
  const s = { fill: "none", stroke: "currentColor", strokeWidth: 1.4, strokeLinecap: "round" as const };
  return (
    <svg viewBox="0 0 24 14" width="22" height="13" aria-hidden>
      <rect x="2" y="9" width="20" height="2.6" rx="0.5" {...s} />
      {id !== "none" && <path d="M2.7 9 V5.4 M21.3 9 V5.4" {...s} />}
      {id === "lid" && <path d="M2 3.8 H11.4 M12.6 3.8 H22" {...s} />}
    </svg>
  );
}

/** The clear height of each compartment, folded away: set one and the ones left on equal share the rest. */
function Compartments({ option, values, result, update }: {
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const layout = useLayout(result, option.id);
  const n = (values.shelves ?? 2) - 1;
  const actual = layout.compartments_mm ?? [];
  const total = layout.compartments_total_mm ?? 0;
  const least = layout.min_gap_mm ?? 150;
  if (n < 2 || actual.length !== n || !total) return null;
  const set = values.compartments_mm && values.compartments_mm.length === n ? values.compartments_mm : Array(n).fill(0);
  const custom = set.some((v) => v > 0);
  /** Heights with compartment i set to v; at least one other stays on equal share (the lowest one if none). */
  const withValue = (i: number, v: number) => {
    const next = set.map((x, j) => (j === i ? v : x));
    if (!next.some((x, j) => j !== i && x === 0)) next[i === n - 1 ? n - 2 : n - 1] = 0;
    return next;
  };
  const maxFor = (i: number) => {
    const next = withValue(i, least);
    const fixed = next.reduce((s, x, j) => s + (j !== i && x > 0 ? x : 0), 0);
    const free = next.filter((x, j) => j !== i && x === 0).length;
    return Math.max(least, Math.floor((total - fixed - free * least) / 10) * 10);
  };
  const perCol = perColumn(values.fronts ?? [], n, values.columns ?? 1, "open");
  const fronts = perCol.every((c) => c.join() === perCol[0].join()) ? perCol[0] : [];
  const kinds = new Map((option.fronts ?? []).map((k) => [k.id, k.label]));
  return (
    <details className="disclose">
      <summary>
        Compartment heights
        <span className="disclose-value">{custom ? "your own" : "all equal"}</span>
      </summary>
      {actual.map((h, i) => {
        const kind = fronts[i] && fronts[i] !== "open" ? kinds.get(fronts[i]) : null;
        return (
          <Slider
            key={i}
            label={`${i + 1}${i === 0 ? " (top)" : i === n - 1 ? " (bottom)" : ""}${kind ? ` · ${kind}` : ""}`}
            value={Math.round(h)}
            min={least}
            max={maxFor(i)}
            step={10}
            onChange={(v) => update({ compartments_mm: withValue(i, v), drawer_travel_mm: null })}
            hint={set[i] === 0 ? "shares what is left" : undefined}
          />
        );
      })}
      {custom && (
        <button className="link fit-reset" onClick={() => update({ compartments_mm: null, drawer_travel_mm: null })}>
          Make them all equal again
        </button>
      )}
      <p className="fine">Clear height inside each compartment, top to bottom.</p>
    </details>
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
            <Compare items={h.options} active={now} />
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
  const rows = (v.shelves ?? 2) - 1;
  const cols = v.columns ?? 1;
  const same = (a: string[] | undefined, b: string[] | null, fill: string) =>
    a === undefined || packColumns(perColumn(a, rows, cols, fill)).join() === packColumns(perColumn(b ?? [], rows, cols, fill)).join();
  return (
    (p.length_mm === undefined || p.length_mm === v.length_mm) &&
    (p.width_mm === undefined || p.width_mm === v.width_mm) &&
    (p.height_mm === undefined || p.height_mm === v.height_mm) &&
    (p.shelves === undefined || p.shelves === v.shelves) &&
    (p.columns === undefined || p.columns === cols) &&
    (p.top_shape === undefined || p.top_shape === (v.top_shape ?? "rectangle")) &&
    (p.headboard === undefined || p.headboard === !!v.headboard) &&
    same(p.fronts, v.fronts, "open") &&
    same(p.inside, v.inside, "none")
  );
}

/** One list per column, each `rows` long, as the server reads a flat list (spec.per_column). */
export function perColumn(values: string[], rows: number, cols: number, fill: string): string[][] {
  if (rows <= 0) return Array.from({ length: Math.max(1, cols) }, () => []);
  cols = Math.max(1, cols);
  const fit = (c: string[]) => [...Array(Math.max(0, rows - c.length)).fill(fill), ...c].slice(-rows);
  if (cols > 1 && values.length > rows && values.length % cols === 0) {
    const size = values.length / cols;
    return Array.from({ length: cols }, (_, i) => fit(values.slice(i * size, (i + 1) * size)));
  }
  return Array.from({ length: cols }, () => fit(values));
}

/** The flat list a spec stores: one column's list when every column is alike, else all of them in a row. */
export function packColumns(columns: string[][]): string[] {
  return columns.every((c) => c.join() === columns[0].join()) ? [...columns[0]] : columns.flat();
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

/** A front per compartment, top compartment first; with columns, one column at a time or all alike. */
function Fronts({ catalog, option, values, result, update }: {
  catalog: CatalogInfo; option: OptionInfo; values: Values; result: DesignResult | null;
  update: (p: Partial<DesignSpec>) => void;
}) {
  const kinds = option.fronts ?? [];
  const insideKinds = option.controls.includes("inside") ? option.inside ?? [] : [];
  const n = (values.shelves ?? 2) - 1;
  const cols = values.columns ?? 1;
  const fronts = perColumn(values.fronts ?? [], n, cols, "open");
  const inside = perColumn(values.inside ?? [], n, cols, "none");
  const alike = fronts.every((c) => c.join() === fronts[0].join()) && inside.every((c) => c.join() === inside[0].join());
  // which column the rows edit: null edits every column at once
  const [picked, setPicked] = useState<number | null>(null);
  const col = cols > 1 && picked !== null && picked < cols ? picked : cols > 1 && !alike ? 0 : null;
  if (!kinds.length || n <= 0) return null;
  const shown = col ?? 0;
  const set = (i: number, front: string | null, ins: string | null) => {
    const f = fronts.map((c, j) => (col === null || j === col ? c.map((x, k) => (k === i && front !== null ? front : x)) : c));
    const inn = inside.map((c, j) =>
      col === null || j === col
        ? c.map((x, k) => (k !== i ? x : ins !== null ? ins : front !== null && front !== "doors" ? "none" : x))
        : c,
    );
    const packed = packColumns(inn);
    update({
      fronts: packColumns(f),
      ...(insideKinds.length ? { inside: packed.every((x) => x === "none") ? null : packed } : {}),
      drawer_travel_mm: null,
    });
  };
  const anyDrawer = fronts.some((c) => c.includes("drawer"));
  return (
    <section>
      <h3>Fronts</h3>
      <p className="field-note">
        Top to bottom, one per compartment. The shelves around a front are glued in.
      </p>
      {cols > 1 && (
        <div className="field">
          <label>Column</label>
          <div className="seg" role="radiogroup" aria-label="Column to set">
            <button
              role="radio" aria-checked={col === null} className={col === null ? "active" : ""}
              title="Every column gets the same fronts"
              onClick={() => {
                setPicked(null);
                if (!alike) {
                  const ins = packColumns(inside.map(() => inside[shown]));
                  update({
                    fronts: [...fronts[shown]],
                    ...(insideKinds.length ? { inside: ins.every((x) => x === "none") ? null : ins } : {}),
                    drawer_travel_mm: null,
                  });
                }
              }}
            >
              All alike
            </button>
            {fronts.map((_, j) => (
              <button
                key={j} role="radio" aria-checked={col === j} className={col === j ? "active" : ""}
                title={`Only column ${j + 1}, counted from the left`}
                onClick={() => setPicked(j)}
              >
                {j + 1}
              </button>
            ))}
          </div>
        </div>
      )}
      <ol className="fronts">
        {fronts[shown].map((f, i) => (
          <li key={i}>
            <span className="fronts-n" aria-hidden>{i + 1}</span>
            <div className="fronts-row">
              <div className="seg fronts-seg" role="radiogroup" aria-label={`Compartment ${i + 1}`}>
                {kinds.map((k) => (
                  <button
                    key={k.id}
                    role="radio"
                    aria-checked={f === k.id}
                    className={f === k.id ? "active" : ""}
                    title={FRONT_HINT[k.id] ?? k.label}
                    onClick={() => set(i, k.id, null)}
                  >
                    {k.label}
                  </button>
                ))}
              </div>
              {insideKinds.length > 0 && f === "doors" && (
                <label className="fronts-inside">
                  Behind the doors
                  <select value={inside[shown][i]} onChange={(e) => set(i, null, e.target.value)}>
                    {insideKinds.map((k) => (
                      <option key={k.id} value={k.id}>{k.label}</option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </li>
        ))}
      </ol>
      <Compare items={kinds.map((k) => ({ ...k, name: k.label }))} active="" title="Compare fronts" />
      {option.controls.includes("compartments_mm") && <Compartments option={option} values={values} result={result} update={update} />}
      {option.controls.includes("drawer_insert") && anyDrawer && (
        <DividerChoice
          inserts={catalog.drawers?.inserts ?? []}
          insert={values.drawer_insert ?? "none"}
          update={update}
        />
      )}
    </section>
  );
}

/** A wall shelf: the wall it goes on, how high it hangs, what goes on it and how many fixings carry it. */
function WallMount({ catalog, option, values, result, update }: {
  catalog: CatalogInfo;
  option: OptionInfo;
  values: Values;
  result: DesignResult | null;
  update: (patch: Partial<DesignSpec>) => void;
}) {
  const walls = catalog.walls ?? [];
  const loads = catalog.shelf_loads ?? [];
  const lim = option.limits;
  const mountCn = values.hardware.mount ?? option.hardware?.mount?.[0] ?? "";
  const allowed = (catalog.connections[mountCn]?.params.walls as string[] | undefined) ?? null;
  const fixName = (catalog.connections[mountCn]?.name ?? "").toLowerCase();
  const wall = walls.find((w) => w.id === values.wall);
  const load = loads.find((x) => x.id === values.shelf_load);
  const hung = result?.hung && result.spec.option === option.id ? result.hung : null;
  const count = hung?.mount.count ?? null;
  const per = option.roles.boards ? " per board" : "";
  const [lo, hi] = lim.supports ?? [2, 6];
  return (
    <section className="wall-mount">
      <h3>Wall</h3>
      <div className="field">
        <label>What the wall is made of</label>
        <div className="part-choices fit-choices" role="radiogroup" aria-label="Wall">
          {walls.map((w) => {
            const ok = !allowed || allowed.includes(w.id);
            return (
              <button
                key={w.id}
                role="radio"
                aria-checked={w.id === values.wall}
                className={"part-choice" + (w.id === values.wall ? " active" : "") + (ok ? "" : " muted")}
                title={ok ? w.hint : `Not with ${fixName}: choose another wall fixing below`}
                onClick={() => w.id !== values.wall && update({ wall: w.id })}
              >
                <span className="choice-main">{w.label}</span>
              </button>
            );
          })}
        </div>
        {wall && (
          <p className="field-note">
            {wall.hint}. {wall.plug}, {wall.load_n} N per plug.
          </p>
        )}
      </div>
      {values.mount_height_mm !== null && lim.mount_height_mm && (
        <Slider
          label={option.labels.mount_height_mm ?? "Height above the floor"}
          value={values.mount_height_mm}
          min={lim.mount_height_mm[0]}
          max={lim.mount_height_mm[1]}
          hint={option.roles.boards ? "underside of the lowest board" : "bottom edge of the box"}
          onChange={(v) => update({ mount_height_mm: v })}
        />
      )}
      <div className="field">
        <label>What goes on it</label>
        <div className="seg">
          {loads.map((x) => (
            <button key={x.id} className={x.id === values.shelf_load ? "active" : ""} title={x.hint}
                    onClick={() => update({ shelf_load: x.id })}>
              {x.label}
            </button>
          ))}
        </div>
        {load && <p className="field-note">{load.hint}: checked with {load.kg_per_m} kg per metre of shelf.</p>}
      </div>
      <div className="field">
        <label>Fixings{per}</label>
        <div className="seg">
          <button className={values.supports === null ? "active" : ""} onClick={() => update({ supports: null })}
                  title="The fewest that pass the checks">
            Auto{values.supports === null && count ? ` · ${count}` : ""}
          </button>
          {Array.from({ length: hi - lo + 1 }, (_, k) => lo + k).map((k) => (
            <button key={k} className={values.supports === k ? "active" : ""} onClick={() => update({ supports: k })}>
              {k}
            </button>
          ))}
        </div>
      </div>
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
  const ownHeight = freeHeight(option);
  const lim = option.limits;
  const product = catalog.products.find((p) => p.id === option.product);
  const styles = catalog.options.filter((o) => o.product === option.product);
  const sections = result?.leg_sections ?? [];
  const measurements = result?.measurements ?? [];
  const label = (k: string) => option.labels[k] ?? k;
  const slab = option.structure.id === "ST-03";
  const shape: TopShape = values.top_shape ?? "rectangle";
  // a shape the style leaves out can still be set when the legs stand in a ring (the design assistant's set_legs):
  // show it so the control says what the top is
  const offered = option.shapes ?? [];
  const shapes = offered.includes(shape) || !offered.length
    ? offered
    : (["rectangle", "rounded", "round", "oval"] as TopShape[]).filter((s) => s === shape || offered.includes(s));
  const round = shape === "round";
  // a style without round tops sends no diameter range; legs in a ring may still carry one (spec.round_limits)
  const roundLim = option.round_limits && option.round_limits.length === 2 ? option.round_limits
    : lim.length_mm && lim.width_mm ? [lim.width_mm[0], Math.min(lim.length_mm[1], lim.width_mm[1])] : null;
  const setShape = (sh: TopShape) => {
    if (sh === "round" && roundLim) {
      const d = Math.min(roundLim[1], Math.max(roundLim[0], values.length_mm));
      update({ top_shape: sh, length_mm: d, width_mm: d });
    } else update({ top_shape: sh });
  };
  const grown = Object.values(option.heights).some((h) => h.label);
  const ageTitle = option.family === "seat" ? (grown ? "Who sits on it (seat height)" : "Child's age (seat height)")
    : grown ? "Who it is for" : "Child's age";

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
          <h3>{product?.pieces ? "Piece" : "Style"}</h3>
          <div className="cards two">
            {styles.map((o) => (
              <button
                key={o.id}
                className={"card option" + (o.id === option.id ? " active" : "")}
                onClick={() => setOption(o.id)}
              >
                <StructurePictogram structure={o.structure.id} product={o.product} id={o.id} low={o.family === "seat"} fronts={o.controls.includes("fronts")} lid={o.lid} />
                <div className="card-title">{o.name}</div>
                <div className="card-sub">{o.tagline}</div>
                <div className="badges">
                  <span className="badge">{TOOL_TIER[o.tool_tier] ?? o.tool_tier}</span>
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
                  // an age group brings its own height back (a height of its own is left behind)
                  onClick={() => update({ size_mark: m.size_mark, ...(ownHeight ? { height_mm: null } : {}) })}
                  title={`For ${h?.label ? h.label.toLowerCase() + "s" : m.age_indication.toLowerCase()}: ${h?.height_mm ?? m.table_height_mm} mm high`}
                >
                  <span className="dot" style={{ background: MARK_COLOURS[m.colour] ?? "#ccc" }} />
                  <span className="mark-age">{age}</span>
                  <span className="mark-sub">{h?.label ? "" : "yrs"}</span>
                  <span className="mark-h">{h?.height_mm ?? m.table_height_mm} mm</span>
                </button>
              );
            })}
          </div>
          {ownHeight && values.height_mm !== null && (
            <p className="own-height">
              Built {values.height_mm} mm high, a height of its own; checked against the age group.{" "}
              <button className="link" onClick={() => update({ height_mm: null })}>
                Back to {option.heights[String(values.size_mark)]?.height_mm ?? ""} mm
              </button>
            </p>
          )}
          <p className="fine">
            {option.height_from === "seat" ? "Seat" : "Table"} heights follow the school-furniture sizes for each age
            group (EN 1729-1, from secondary sources until the standard is bought)
            {!grown ? "." : option.product === "desk" ? "; the adult desk uses 740 mm (NEN 527)."
              : `; the adult size is a project value (${Object.values(option.heights).find((h) => h.label)?.height_mm} mm).`}
          </p>
        </section>
      )}

      <section>
        <h3>{option.family === "carcass" || option.family === "wall" ? "Size" : option.family === "bed" ? "Mattress and frame" : `Size of the ${option.surface.label.toLowerCase()}`}</h3>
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
            hint={option.family === "carcass" ? "shelves span this way" : option.family === "bed" ? "the frame is 10 mm larger inside" : "grain runs this way"}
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
        {has("height_mm") && values.height_mm !== null && lim.height_mm && !(option.roles.boards && values.shelves === 1) && (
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
            hint={option.family === "wall" ? (option.roles.boards ? "each on its own fixings" : "top and bottom included")
              : "fixed top and bottom included"}
            onChange={(v) => {
              // fronts and contents set per column keep their bottom end in every column
              const cols = values.columns ?? 1;
              const rows = (values.shelves ?? 2) - 1;
              const refit = (list: string[] | null, fill: string) =>
                packColumns(perColumn(list ?? [], rows, cols, fill).map((c) => perColumn(c, v - 1, 1, fill)[0]));
              const ins = refit(values.inside, "none");
              update({
                shelves: v,
                ...(has("fronts") && cols > 1 ? { fronts: refit(values.fronts, "open") } : {}),
                ...(has("inside") && values.inside?.length ? { inside: ins.every((x) => x === "none") ? null : ins } : {}),
              });
            }}
          />
        )}
        {has("columns") && values.columns !== null && lim.columns && lim.columns[1] > lim.columns[0] && (
          <Slider
            label={label("columns")}
            value={values.columns}
            min={lim.columns[0]}
            max={lim.columns[1]}
            step={1}
            unit=""
            hint={values.columns > 1 ? "upright dividers shorten what a shelf spans" : "side by side, with a divider between"}
            onChange={(v) => {
              // fronts set per column no longer line up: keep the first column's for all
              const rows = (values.shelves ?? 2) - 1;
              const f = perColumn(values.fronts ?? [], rows, values.columns ?? 1, "open")[0];
              const i = perColumn(values.inside ?? [], rows, values.columns ?? 1, "none")[0];
              update({
                columns: v,
                ...(has("fronts") ? { fronts: f } : {}),
                ...(has("inside") ? { inside: i.every((x) => x === "none") ? null : i } : {}),
                drawer_travel_mm: null,
              });
            }}
          />
        )}
        {has("compartments_mm") && !has("fronts") && (
          <Compartments option={option} values={values} result={result} update={update} />
        )}
        {option.presets.length > 0 && (
          <div className="presets">
            {option.presets.map((p) => (
              <button
                key={p.label}
                className={"chip" + (presetMatches(p, values) ? " active" : "")}
                onClick={() => {
                  const { label: _l, ...patch } = p;
                  // a preset with its own fronts starts clean: no contents or heights left from before
                  update({
                    ...(p.fronts && has("inside") ? { inside: null } : {}),
                    ...(p.fronts && has("compartments_mm") ? { compartments_mm: null } : {}),
                    ...(p.fronts ? { drawer_travel_mm: null } : {}),
                    ...patch,
                  });
                }}
              >
                {p.label} <span>{presetText(p)}</span>
              </button>
            ))}
          </div>
        )}
      </section>

      {has("wall") && <WallMount catalog={catalog} option={option} values={values} result={result} update={update} />}

      {has("fronts") && <Fronts catalog={catalog} option={option} values={values} result={result} update={update} />}

      {has("tray") && <PlayTop option={option} values={values} result={result} update={update} />}

      {has("drawers") && values.drawers !== null && lim.drawers && (
        <Drawers catalog={catalog} option={option} values={values} result={result} update={update} />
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

      {has("headboard") && values.headboard !== null && (
        <section>
          <label className="switch">
            <input type="checkbox" checked={values.headboard} onChange={(e) => update({ headboard: e.target.checked })} />
            <span className="switch-track" aria-hidden />
            <span>
              <b>Headboard</b>
              <small>The head panel stands up behind the pillow. Without it, both ends are as low as the side rails.</small>
            </span>
          </label>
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
