import { useEffect, useRef, useState } from "react";
import type { RoomLook, RoomPlace } from "../three/room";
import { wallMode } from "../three/room";
import type { RoomFit, RoomInfo, RoomPlaceId, RoomSettings } from "../types";
import { StatusIcon } from "./ChecksPanel";
import { IconCamera, IconDownload, IconRoom } from "./icons";

/**
 * The room the piece is shown in: its size, floor, wall paint and where the piece stands, kept in this
 * browser. The room is the person's, not the design's: it never changes the piece or its price.
 */

const KEY = "fc.room.v1";

export function loadRoom(info?: RoomInfo): RoomSettings {
  const d = info?.default ?? { width_mm: 4000, depth_mm: 3500, height_mm: 2500, floor: "oak", walls: "white" };
  const base: RoomSettings = { on: false, place: "auto", ...d };
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...base, ...JSON.parse(raw) } : base;
  } catch {
    return base;
  }
}

export function storeRoom(r: RoomSettings) {
  try {
    localStorage.setItem(KEY, JSON.stringify(r));
  } catch {
    // storage full or blocked: the room lasts for this visit only
  }
}

/** The room's values kept inside the catalog's limits, unknown floors and paints back to the defaults. */
export function cleanRoom(r: RoomSettings, info: RoomInfo): RoomSettings {
  const clamp = (k: "width_mm" | "depth_mm" | "height_mm") => {
    const [lo, hi] = info.limits[k];
    const v = Number.isFinite(r[k]) ? r[k] : info.default[k];
    return Math.round(Math.min(hi, Math.max(lo, v)) / 10) * 10;
  };
  return {
    on: !!r.on,
    width_mm: clamp("width_mm"),
    depth_mm: clamp("depth_mm"),
    height_mm: clamp("height_mm"),
    place: r.place === "auto" || info.places.some((p) => p.id === r.place) ? r.place : "auto",
    floor: info.floors.some((f) => f.id === r.floor) ? r.floor : info.default.floor,
    walls: info.walls.some((w) => w.id === r.walls) ? r.walls : info.default.walls,
  };
}

/** Where the piece stands: the person's pick, else where this kind of piece usually stands. */
export function placeOf(r: RoomSettings, info: RoomInfo, family: string, product: string): RoomPlaceId {
  let place: RoomPlaceId = r.place === "auto" ? info.place_by_product[product] ?? info.place_by_family[family] ?? "middle" : r.place;
  if (wallMode(family, product) === "hangs" && place === "middle") place = "wall";
  return place;
}

/** What the 3D view draws for this room and piece; null when the room is off. */
export function roomLook(r: RoomSettings, info: RoomInfo | undefined, family: string, product: string): RoomLook | null {
  if (!r.on || !info) return null;
  const floor = info.floors.find((f) => f.id === r.floor) ?? info.floors[0];
  const wall = info.walls.find((w) => w.id === r.walls) ?? info.walls[0];
  return {
    width: r.width_mm / 1000,
    depth: r.depth_mm / 1000,
    height: r.height_mm / 1000,
    place: placeOf(r, info, family, product) as RoomPlace,
    floor,
    wall: wall.colour,
    mode: wallMode(family, product),
    turned: family === "bed",
  };
}

const FLOOR_SWATCH: Record<string, string> = { Eiche: "#b88a58", Fichte: "#e3c592", Buche: "#d3a37a" };

function swatchOf(f: RoomInfo["floors"][number]) {
  return f.kind === "planks" ? FLOOR_SWATCH[f.species ?? ""] ?? "#c09060" : f.colour ?? "#ccc";
}

/** A size field in centimetres: typed freely, kept inside the limits when it is left or Enter is pressed. */
function SizeField({ label, hint, value, limits, onChange }: {
  label: string; hint: string; value: number; limits: [number, number]; onChange: (mm: number) => void;
}) {
  const [text, setText] = useState(String(Math.round(value / 10)));
  useEffect(() => setText(String(Math.round(value / 10))), [value]);
  const commit = () => {
    const cm = Number(text.replace(",", "."));
    if (!Number.isFinite(cm) || cm <= 0) {
      setText(String(Math.round(value / 10)));
      return;
    }
    const mm = Math.round(Math.min(limits[1], Math.max(limits[0], cm * 10)) / 10) * 10;
    setText(String(mm / 10));
    if (mm !== value) onChange(mm);
  };
  return (
    <label className="room-size">
      <span className="room-size-label">{label}</span>
      <span className="room-size-input">
        <input
          type="number"
          inputMode="decimal"
          min={limits[0] / 10}
          max={limits[1] / 10}
          step={5}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
          aria-label={`${label} in cm`}
        />
        <span>cm</span>
      </span>
      <span className="room-size-hint">{hint}</span>
    </label>
  );
}

export function RoomMenu({
  value, onChange, info, family, product, fit, onEyeLevel, onPicture,
}: {
  value: RoomSettings;
  onChange: (r: RoomSettings) => void;
  info: RoomInfo;
  family: string;
  product: string;
  fit: RoomFit | null;
  onEyeLevel: () => void;
  onPicture: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const set = (patch: Partial<RoomSettings>) => onChange({ ...value, ...patch });
  const place = placeOf(value, info, family, product);
  const hangs = wallMode(family, product) === "hangs";
  const floor = info.floors.find((f) => f.id === value.floor) ?? info.floors[0];
  const wall = info.walls.find((w) => w.id === value.walls) ?? info.walls[0];
  const flagged = value.on && fit && fit.status !== "pass";
  const notes = fit ? [...fit.notes].sort((a, b) => rank(a.status) - rank(b.status)) : [];

  return (
    <div className="fig-wrap room-wrap" ref={box}>
      <button
        className={"toggle" + (value.on ? " on" : "")}
        onClick={() => {
          if (!value.on) {
            set({ on: true });
            setOpen(true);
          } else setOpen(!open);
        }}
        title={value.on ? "The room" : "Show it in a room"}
        aria-label="Room"
        aria-expanded={open}
      >
        <IconRoom width={17} height={17} />
        {flagged && <span className={"room-flag " + fit!.status} aria-hidden />}
      </button>
      {open && (
        <div className="fig-menu room-menu" role="group" aria-label="Room">
          <label className="switch room-head">
            <input type="checkbox" checked={value.on} onChange={(e) => set({ on: e.target.checked })} />
            <span className="switch-track" aria-hidden />
            <span>
              <b>Show it in a room</b>
              <small>Your room's size. The design stays as it is.</small>
            </span>
          </label>
          {value.on && (
            <>
              <div className="room-sizes">
                <SizeField label="Width" hint="along the wall" value={value.width_mm} limits={info.limits.width_mm} onChange={(v) => set({ width_mm: v })} />
                <SizeField label="Depth" hint="into the room" value={value.depth_mm} limits={info.limits.depth_mm} onChange={(v) => set({ depth_mm: v })} />
                <SizeField label="Height" hint="to the ceiling" value={value.height_mm} limits={info.limits.height_mm} onChange={(v) => set({ height_mm: v })} />
              </div>
              <div className="room-row">
                <span className="room-row-label">Stands</span>
                <div className="room-places" role="radiogroup" aria-label="Where it stands">
                  {info.places
                    .filter((p) => !(hangs && p.id === "middle"))
                    .map((p) => (
                      <button
                        key={p.id}
                        role="radio"
                        aria-checked={place === p.id}
                        className={place === p.id ? "active" : ""}
                        onClick={() => set({ place: p.id })}
                        title={p.label}
                      >
                        <PlaceIcon place={p.id} />
                        <span>{p.id === "wall" ? "Wall" : p.id === "middle" ? "Middle" : p.id === "left" ? "Left" : "Right"}</span>
                      </button>
                    ))}
                </div>
              </div>
              <div className="room-row">
                <span className="room-row-label">Floor</span>
                <div className="room-swatches" role="radiogroup" aria-label="Floor">
                  {info.floors.map((f) => (
                    <button
                      key={f.id}
                      role="radio"
                      aria-checked={f.id === floor.id}
                      className={"room-swatch " + f.kind + (f.id === floor.id ? " active" : "")}
                      style={{ ["--sw" as string]: swatchOf(f) }}
                      onClick={() => set({ floor: f.id })}
                      title={f.label}
                      aria-label={f.label}
                    />
                  ))}
                </div>
                <span className="room-pick">{floor.label}</span>
              </div>
              <div className="room-row">
                <span className="room-row-label">Walls</span>
                <div className="room-swatches" role="radiogroup" aria-label="Wall paint">
                  {info.walls.map((w) => (
                    <button
                      key={w.id}
                      role="radio"
                      aria-checked={w.id === wall.id}
                      className={"room-swatch" + (w.id === wall.id ? " active" : "")}
                      style={{ ["--sw" as string]: w.colour }}
                      onClick={() => set({ walls: w.id })}
                      title={w.label}
                      aria-label={w.label}
                    />
                  ))}
                </div>
                <span className="room-pick">{wall.label}</span>
              </div>
              {notes.length > 0 && (
                <ul className="room-fit" aria-live="polite">
                  {notes.map((n) => (
                    <li key={n.text} className={n.status}>
                      <StatusIcon status={n.status} size={14} />
                      <span>{n.text}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="room-actions">
                <button className="btn ghost" onClick={onEyeLevel} title="Stand in the room and look at it">
                  <IconCamera width={16} height={16} /> Eye level
                </button>
                <button className="btn ghost" onClick={onPicture} title="Save the view as a picture">
                  <IconDownload width={16} height={16} /> Save picture
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

const rank = (s: string) => (s === "fail" ? 0 : s === "warn" ? 1 : 2);

/** A plan of the room seen from above, the piece drawn where it stands. */
function PlaceIcon({ place }: { place: RoomPlaceId }) {
  const piece = {
    wall: <rect x="8" y="5" width="8" height="4" rx="0.8" />,
    left: <rect x="5" y="5" width="7" height="4" rx="0.8" />,
    right: <rect x="12" y="5" width="7" height="4" rx="0.8" />,
    middle: <rect x="8.5" y="10" width="7" height="5" rx="0.8" />,
  }[place];
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" aria-hidden>
      <path d="M4 4h16v16H4z" opacity="0.55" />
      <g fill="currentColor" stroke="none">{piece}</g>
    </svg>
  );
}
