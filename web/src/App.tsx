import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fetchCatalog, fetchDesign, fetchFixes, fetchPart, fetchPartPreview, fetchRoomFit, retrying, type Fix } from "./api";
import { useAssistant, type AgentInfo, type ChatEvent } from "./assistant";
import { applyPatch, patchIsIn, type Choice, type ChoiceSet } from "./choices";
import { cutListText, money, shoppingCsv } from "./exporters";
import { nudge, partGrips, roundRange, sizeGrips, type Grip } from "./grips";
import { useSpecHistory } from "./history";
import { drawManualPictures, fetchManualPdf } from "./manual";
import { backInDesigner, keepAddress, navOf, record } from "./nav";
import { usePull } from "./pull";
import { fetchStep, loadGuide, saveGuide, stepFor, type Guide, type StepData } from "./steps";
import {
  clearDraft, compactSpec, decodeHash, deleteDesign, designFile, download, encodeHash, listDesigns, loadDraft, newId,
  putDesign, readDesignFile, shareUrl, slug, storeDraft, type SavedDesign,
} from "./storage";
import { PRESETS, type CameraPreset } from "./three/camera";
import type { PullHandlers } from "./three/Grips";
import type { ViewState } from "./three/Model";
import { Viewer, type CameraCommand, type Pin, type ViewerHandle } from "./three/Viewer";
import { holeMarks } from "./three/Holes";
import {
  freeHeight, hasModel, isGood, type CatalogInfo, type DesignResult, type DesignSpec, type HardwareChoice, type ModelResult,
  type OptionInfo, type PartInfo, type PartOption, type PartPreview, type RoomFit, type RoomSettings,
} from "./types";
import { AgentAvatar, ChatPanel, FALLBACK_AGENT } from "./ui/ChatPanel";
import { checkVerdict, ChecksPanel, StatusIcon } from "./ui/ChecksPanel";
import { DesignPanel, MARK_COLOURS, type Values } from "./ui/DesignPanel";
import { DesignsDrawer } from "./ui/DesignsDrawer";
import { DimEditor, type DimField } from "./ui/DimEditor";
import { Gallery } from "./ui/Gallery";
import { StepPanel, StepRail, type BuildFacts } from "./ui/Steps";
import { TeamNotes } from "./ui/TeamNotes";
import { ScaleMenu } from "./ui/ScaleMenu";
import { loadScale, sceneFor, scalePlan, storeScale, wishes, type ScaleChoice } from "./scale";
import { FilmBar } from "./ui/FilmBar";
import { FilmPlayer } from "./film/player";
import { GuidePanel, manualLabel } from "./ui/GuidePanel";
import {
  IconChart, IconCheck, IconClose, IconCube, IconDrawer, IconExplode, IconFolder, IconPause, IconPlay, IconReset,
  IconEye, IconHoles, IconMore, IconPlan, IconRedo, IconRuler, IconSave, IconShare, IconUndo, IconWarn,
} from "./ui/icons";
import { quality } from "./quality";
import { loadViewMode, storeViewMode, VIEW_MODES, type ViewMode } from "./viewmode";
import { MaterialsPanel } from "./ui/MaterialsPanel";
import { PartPanel, type PartChange } from "./ui/PartPanel";
import { wallMode } from "./three/room";
import { cleanRoom, loadRoom, RoomMenu, roomLook, storeRoom } from "./ui/RoomMenu";

type Tab = "design" | "checks" | "materials" | "guide";

/** What an agent is doing right now, shown over the 3D view. */
interface Presence {
  agent: string;
  label: string;
  until: number; // ms timestamp; Infinity while working
}

const PRESET_OF: Record<string, CameraPreset> = { "3d": "persp", front: "front", side: "side", top: "top" };
const DETAILS_KEY = "fc.details.v1";
const PHONE = "(max-width: 760px)";

function initialState(): { spec: DesignSpec; name: string; savedId: string | null; started: boolean } {
  const fromLink = decodeHash(location.hash);
  if (fromLink) return { spec: fromLink.spec, name: fromLink.name, savedId: null, started: true };
  const draft = loadDraft();
  if (draft?.spec?.option) return { ...draft, started: true };
  // a first visit: nothing is designed yet, so the stage offers the kinds of furniture to start from
  return { spec: { option: "PT-A" }, name: "", savedId: null, started: false };
}

/** The chosen board thicknesses another style can take: the same part, with the thickness in its range. */
function keepThickness(chosen: Record<string, number> | undefined, o: OptionInfo): Record<string, number> {
  return Object.fromEntries(
    Object.entries(chosen ?? {}).filter(([role, mm]) => {
      const r = o.roles[role]?.thickness;
      return !!r && r[0] <= mm && mm <= r[1];
    }),
  );
}

const within = (o: OptionInfo, k: string, v: number | null | undefined) =>
  v !== null && v !== undefined && !!o.limits[k] && v >= o.limits[k][0] && v <= o.limits[k][1];

/** The foot of the 3D view the build film's card covers (pixels). */
const FILM_FOOT = 168;
/** `?debug` in the address lets test scripts move the build film. */
const DEBUG = new URLSearchParams(location.search).has("debug");

export default function App() {
  const init = useMemo(initialState, []);
  const [catalog, setCatalog] = useState<CatalogInfo | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [spec, setSpec] = useState<DesignSpec>(init.spec);
  // false until there is a design: one picked from the gallery, built by the chat, opened or imported
  const [started, setStarted] = useState(init.started);
  const blank = useRef<DesignSpec | null>(init.started ? null : init.spec); // the stand-in while nothing is designed
  useEffect(() => {
    if (spec !== blank.current) setStarted(true);
  }, [spec]);
  const [name, setName] = useState(init.name);
  const [savedId, setSavedId] = useState<string | null>(init.savedId);
  const [savedSnapshot, setSavedSnapshot] = useState<string>(() => {
    const d = init.savedId ? listDesigns().find((x) => x.id === init.savedId) : undefined;
    return d ? JSON.stringify(compactSpec(d.spec)) + d.name : "";
  });
  const [result, setResult] = useState<DesignResult | null>(null);
  // The last result with geometry: kept on screen (greyed) while a design can't be built at all.
  const [model, setModel] = useState<ModelResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>("design");
  const [step, setStep] = useState(0);
  const [exploded, setExploded] = useState(false);
  const [opened, setOpened] = useState(false); // drawers, doors and flaps shown open
  const [playing, setPlaying] = useState(false); // drawers, doors and flaps opening and closing in a loop
  // doors, drawers and flaps opened one by one (right-click or hold a finger on one)
  const [openOne, setOpenOne] = useState<Set<string>>(() => new Set());
  // Drill-plan rows picked in the build guide: their holes stand out in 3D (`step:row`)
  const [drillHover, setDrillHover] = useState<string | null>(null);
  const [drillPin, setDrillPin] = useState<string | null>(null);
  // What is drawn over the piece: View (the piece alone), Sizes (dimension lines), Plan (everything),
  // Holes (every drill hole on its part). A room shown since the last visit opens as a picture, in View.
  const [mode, setModeState] = useState<ViewMode>(() => (loadRoom().on ? "view" : loadViewMode()));
  const setMode = useCallback((m: ViewMode) => {
    setModeState(m);
    storeViewMode(m);
  }, []);
  // Holes pulls the piece apart (the holes between parts show then); leaving Holes puts it back together
  const explodedForHoles = useRef(false);
  // the see-through seat or table beside the piece, in Plan
  const [pair, setPair] = useState(true);
  // people and everyday things beside, on and at the piece
  const [scale, setScaleState] = useState<ScaleChoice>(() => loadScale());
  const setScale = useCallback((c: ScaleChoice) => {
    setScaleState(c);
    storeScale(c);
  }, []);
  const [room, setRoomState] = useState<RoomSettings>(() => loadRoom());
  const [roomFit, setRoomFit] = useState<RoomFit | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [checkFocus, setCheckFocus] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [designs, setDesigns] = useState<SavedDesign[]>(() => listDesigns());
  const [toast, setToast] = useState<string | null>(null);
  const [cam, setCam] = useState<CameraCommand>({ preset: "persp", n: 0 });
  /** The PDF manual being made: pictures drawn so far of all. */
  const [manual, setManual] = useState<{ done: number; total: number } | null>(null);
  const viewer = useRef<ViewerHandle>(null);
  const alertRef = useRef<HTMLDivElement>(null);
  const [inset, setInset] = useState(0);
  // A handle pulled in the 3D view builds the piece along the way; the design itself changes when it is let go.
  const putIn = useRef<(patch: Partial<DesignSpec>) => void>(() => undefined);
  const say = useRef<(msg: string) => void>(() => undefined);
  const { pull, start: startPull, move: movePull, end: endPull } = usePull({
    spec, result, model,
    show: (r, m) => {
      setResult(r);
      setModel(m);
    },
    onDone: (patch) => putIn.current(patch),
    onSprung: (g, v) => say.current(`It can't be built like that, so the ${g.title.toLowerCase()} went back to ${g.text(v)}.`),
  });
  const pulling = pull !== null;
  // Frame the model below a message that covers the top of the stage.
  // (On a phone the message sits at the foot of the stage: there the model is framed above it.)
  const [alertFoot, setAlertFoot] = useState(0);
  useLayoutEffect(() => {
    if (pulling) return; // messages wait while a handle is pulled, and the view must not shift under the hand
    const el = alertRef.current;
    const low = !!el && window.matchMedia(PHONE).matches;
    setInset(el && !low ? Math.max(0, el.offsetTop + el.offsetHeight - 80) : 0);
    setAlertFoot(el && low ? el.offsetHeight : 0);
  });
  // On phones the part pane is a sheet over the lower stage: frame the model above it.
  const stageRef = useRef<HTMLDivElement>(null);
  const sheetRef = useRef<HTMLElement>(null);
  const [insetBottom, setInsetBottom] = useState(0);
  const [, setViewport] = useState(0);
  // A phone has room for one row of tools over the 3D view: the rest waits behind a "more" button.
  const [phone, setPhone] = useState(() => window.matchMedia(PHONE).matches);
  const [moreTools, setMoreTools] = useState(false);
  useEffect(() => {
    const on = () => {
      setViewport((n) => n + 1);
      setPhone(window.matchMedia(PHONE).matches);
    };
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  useLayoutEffect(() => {
    const stage = stageRef.current?.getBoundingClientRect();
    const sheet = sheetRef.current?.getBoundingClientRect();
    const covered = stage && sheet && sheet.top > stage.top + 40 ? Math.max(0, stage.bottom - sheet.top) : 0;
    setInsetBottom(Math.round(covered));
  });

  const reframe = useCallback((preset?: CameraPreset) => setCam((c) => ({ preset: preset ?? c.preset, n: c.n + 1 })), []);

  useEffect(() => {
    fetchCatalog().then(setCatalog, (e) => setLoadError(String(e.message ?? e)));
  }, []);

  // Live design: debounce input changes, cancel stale requests. A request that fails or gets no answer (the
  // demo server waking up, a new version replacing it) is sent again; one that still fails says so on the stage,
  // with a way to try again: the 3D view must never quietly keep showing a design that is no longer the one.
  const [designError, setDesignError] = useState<string | null>(null);
  const [designTry, setDesignTry] = useState(0);
  const [retryingDesign, setRetryingDesign] = useState(false);
  useEffect(() => {
    if (!catalog) return;
    if (pulling) {
      setBusy(false);
      return; // what is on screen belongs to the hand; the design is asked for again when it lets go
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      setBusy(true);
      setDesignError(null);
      setRetryingDesign(false);
      retrying((signal) => fetchDesign(spec, signal), ctrl.signal, { onRetry: () => setRetryingDesign(true) })
        .then((r) => {
          setResult(r);
          if (hasModel(r)) setModel(r);
          setBusy(false);
          setRetryingDesign(false);
        })
        .catch((e) => {
          if (e.name !== "AbortError") {
            setDesignError(String(e.message ?? e));
            setBusy(false);
            setRetryingDesign(false);
          }
        });
    }, 90);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [spec, catalog, designTry, pulling]);
  // The design shown is not the one asked for yet: after a moment, the stage says it is being updated.
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    setSlow(false);
    if (!busy) return;
    const t = window.setTimeout(() => setSlow(true), 700);
    return () => window.clearTimeout(t);
  }, [busy, spec]);

  // A design that fails a check or cannot be built: ask for the single changes that fix it, to offer as buttons.
  const [fixes, setFixes] = useState<Fix[]>([]);
  const stuck = !!result && !result.ok;
  useEffect(() => {
    setFixes([]);
    if (!stuck || pulling) return;
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      fetchFixes(spec, ctrl.signal).then((r) => setFixes(r.fixes), () => undefined);
    }, 300);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [spec, stuck, pulling]);

  // Autosave the draft and keep the address bar a shareable link.
  useEffect(() => {
    if (!started) return;
    storeDraft({ spec, name, savedId });
    keepAddress(window.history, encodeHash(spec, name));
  }, [spec, name, savedId, started]);

  const toastTimer = useRef<number | undefined>(undefined);
  const flash = useCallback((msg: string) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2600);
  }, []);
  say.current = flash;

  const option = catalog?.options.find((o) => o.id === spec.option) ?? catalog?.options[0];
  const product = catalog?.products.find((p) => p.id === option?.product);
  const values: Values | null = useMemo(() => {
    if (!option) return null;
    const resolved = result && result.spec.option === option.id ? result.spec : null;
    const d = option.defaults;
    return {
      option: option.id,
      size_mark: option.size_marks.length ? (spec.size_mark ?? resolved?.size_mark ?? d.size_mark ?? null) : null,
      length_mm: spec.length_mm ?? resolved?.length_mm ?? d.length_mm,
      width_mm: spec.width_mm ?? resolved?.width_mm ?? d.width_mm,
      height_mm: spec.height_mm ?? resolved?.height_mm ?? d.height_mm ?? null,
      shelves: spec.shelves ?? resolved?.shelves ?? d.shelves ?? null,
      sit_on: spec.sit_on ?? resolved?.sit_on ?? false,
      tier: spec.tier ?? resolved?.tier ?? d.tier,
      leg_section_mm: spec.leg_section_mm ?? null,
      leg_inset_mm: spec.leg_inset_mm ?? resolved?.leg_inset_mm ?? d.leg_inset_mm,
      drawers: option.controls.includes("drawers") ? (spec.drawers ?? resolved?.drawers ?? d.drawers ?? 0) : null,
      fronts: option.controls.includes("fronts") ? (spec.fronts ?? resolved?.fronts ?? d.fronts ?? []) : null,
      columns: option.controls.includes("columns") ? (spec.columns ?? resolved?.columns ?? d.columns ?? 1) : null,
      inside: option.controls.includes("inside") ? (spec.inside ?? resolved?.inside ?? d.inside ?? []) : null,
      headboard: option.controls.includes("headboard") ? (spec.headboard ?? resolved?.headboard ?? d.headboard ?? false) : null,
      finish: spec.finish ?? resolved?.finish ?? null,
      drawer_width_mm: spec.drawer_width_mm ?? null,
      drawer_height_mm: spec.drawer_height_mm ?? null,
      drawer_align: spec.drawer_align ?? null,
      drawer_insert: spec.drawer_insert ?? null,
      drawer_depth_mm: spec.drawer_depth_mm ?? null,
      drawer_banks: option.controls.includes("drawer_banks") ? (spec.drawer_banks ?? resolved?.drawer_banks ?? []) : [],
      compartments_mm: spec.compartments_mm ?? resolved?.compartments_mm ?? null,
      tray: option.controls.includes("tray") ? (spec.tray ?? resolved?.tray ?? d.tray ?? "none") : null,
      tray_compartments: option.controls.includes("tray")
        ? (spec.tray_compartments ?? resolved?.tray_compartments ?? d.tray_compartments ?? 0) : null,
      rim_height_mm: option.controls.includes("tray")
        ? (spec.rim_height_mm ?? resolved?.rim_height_mm ?? d.rim_height_mm ?? null) : null,
      species: spec.species ?? {},
      thickness: spec.thickness ?? {},
      prefs: spec.prefs ?? resolved?.prefs ?? [],
      top_shape: option.shapes?.length ? (spec.top_shape ?? resolved?.top_shape ?? d.top_shape ?? "rectangle") : null,
      corner_radius_mm: spec.corner_radius_mm ?? resolved?.corner_radius_mm ?? d.corner_radius_mm ?? null,
      custom: spec.custom ?? [],
      cutouts: spec.cutouts ?? [],
      hardware: spec.hardware ?? {},
      wall: option.controls.includes("wall") ? (spec.wall ?? resolved?.wall ?? d.wall ?? null) : null,
      mount_height_mm: option.controls.includes("mount_height_mm")
        ? (spec.mount_height_mm ?? resolved?.mount_height_mm ?? d.mount_height_mm ?? null) : null,
      supports: spec.supports ?? null,
      shelf_load: option.controls.includes("shelf_load") ? (spec.shelf_load ?? resolved?.shelf_load ?? d.shelf_load ?? null) : null,
    };
  }, [option, spec, result]);

  // The fittings to pick from: the last design of this style that had them, so a pick that does not
  // fit (a long handle on a small drawer) can be taken back from the same list.
  const lastHardware = useRef<{ option: string; list: HardwareChoice[] } | null>(null);
  if (result?.hardware && result.spec.option === option?.id) {
    lastHardware.current = { option: result.spec.option, list: result.hardware };
  }
  const hw = lastHardware.current;
  const hardware = hw && hw.option === option?.id ? hw.list : [];

  const update = useCallback((patch: Partial<DesignSpec>) => setSpec((s) => ({ ...s, ...patch })), []);

  // ---- sizes changed where they are drawn: a tap on a size label in the 3D view ------------------
  const [dimEdit, setDimEdit] = useState<{ key: string; x: number; y: number } | null>(null);
  const dimFields = useMemo(() => {
    const out: Record<string, DimField> = {};
    if (!option || !values || !catalog) return out;
    const lim = option.limits;
    const has = (c: string) => (option.controls as string[]).includes(c);
    const title = (k: string) => option.labels[k] ?? k;
    const number = (k: "length_mm" | "width_mm" | "height_mm" | "mount_height_mm", value: number): DimField => ({
      kind: "number", title: title(k), value, min: lim[k][0], max: lim[k][1], step: 10,
      apply: (v) => update({ [k]: v }),
    });
    if (values.top_shape === "round") {
      const range = roundRange(option);
      if (range) {
        out.len = {
          kind: "number", title: "Diameter", value: values.length_mm, min: range[0], max: range[1], step: 10,
          apply: (v) => update({ length_mm: v, width_mm: v }),
        };
      }
    } else {
      if (has("length_mm") && lim.length_mm) out.len = number("length_mm", values.length_mm);
      if (has("width_mm") && lim.width_mm) out.wid = number("width_mm", values.width_mm);
    }
    if (lim.mount_height_mm && values.mount_height_mm !== null) out.mount = number("mount_height_mm", values.mount_height_mm);
    if (has("height_mm") && lim.height_mm && values.height_mm !== null) out.hgt = number("height_mm", values.height_mm);
    else if (has("size_mark")) {
      const marks = catalog.size_marks.filter((m) => option.size_marks.includes(m.size_mark));
      if (marks.length > 1) {
        out.hgt = {
          kind: "pick", title: "Who it is for", value: values.size_mark,
          note: "The height follows who uses it.",
          options: marks.map((m) => {
            const h = option.heights[String(m.size_mark)];
            return {
              value: m.size_mark,
              label: h?.label || m.age_indication,
              sub: `${h?.height_mm ?? m.table_height_mm ?? ""} mm`,
            };
          }),
          // an age group brings its own height back (a height of its own is left behind)
          apply: (v) => update({ size_mark: v, ...(freeHeight(option) ? { height_mm: null } : {}) }),
        };
      }
    }
    return out;
  }, [option, values, catalog, update]);
  const openDimEdit = useCallback((key: string, at: DOMRect) => {
    const stage = stageRef.current?.getBoundingClientRect();
    if (!stage) return;
    const x = Math.min(stage.width - 130, Math.max(130, at.left + at.width / 2 - stage.left));
    setDimEdit({ key, x, y: Math.min(stage.height - 150, at.bottom - stage.top + 8) });
    setSelected(null);
  }, []);
  const closeDimEdit = useCallback(() => setDimEdit(null), []);
  // another piece has other sizes to change
  useEffect(() => setDimEdit(null), [spec.option]);

  // ---- the part pane: a part clicked in the 3D view ------------------------------------------------
  const [partInfo, setPartInfo] = useState<PartInfo | null>(null);
  const [partError, setPartError] = useState<string | null>(null);
  const [partPreview, setPartPreview] = useState<PartPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [hoverFocus, setHoverFocus] = useState<string[] | null>(null);
  const [undo, setUndo] = useState<{ spec: DesignSpec; label: string } | null>(null);
  const previewCtrl = useRef<AbortController | null>(null);
  // What can change and the suggestions, again after every change to the design.
  useEffect(() => {
    if (!selected || !catalog) {
      setPartInfo(null);
      setPartError(null);
      return;
    }
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      fetchPart(spec, selected, ctrl.signal).then(
        (info) => {
          setPartInfo(info);
          setPartError(null);
        },
        (e) => {
          if (e.name !== "AbortError") setPartError(String(e.message ?? e));
        },
      );
    }, 120);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [selected, spec, catalog]);
  // A question asked about the design as it was no longer applies.
  useEffect(() => {
    previewCtrl.current?.abort();
    setPartPreview(null);
    setPreviewBusy(false);
    setHoverFocus(null);
  }, [selected, spec]);
  useEffect(() => setUndo(null), [selected]);
  useEffect(() => {
    if (!undo) return;
    const t = window.setTimeout(() => setUndo(null), 15000);
    return () => window.clearTimeout(t);
  }, [undo]);
  // A change can take the selected part away (fewer drawers): close the pane then.
  useEffect(() => {
    if (selected && hasModel(result) && !result.parts.some((p) => p.id === selected)) setSelected(null);
  }, [result, selected]);

  const resetView = useCallback(() => {
    setStep(0);
    setSelected(null);
    setCheckFocus(null);
  }, []);

  // ---- the design team (chat) -------------------------------------------------------------------
  // The controls come back open where they were left open, but never over a first visit (the gallery of pieces
  // is the start) and never on a phone, where they cover the whole screen.
  const [detailsOpen, setDetailsOpen] = useState<boolean>(
    () => init.started && localStorage.getItem(DETAILS_KEY) === "1" && !window.matchMedia("(max-width: 760px)").matches,
  );
  useEffect(() => localStorage.setItem(DETAILS_KEY, detailsOpen ? "1" : "0"), [detailsOpen]);
  const openDetails = useCallback((t?: Tab) => {
    if (t) setTab(t);
    setDetailsOpen(true);
    setSelected(null); // the details take the side panel back from a selected part
  }, []);
  const [pins, setPins] = useState<{ key: string; agent: string; part: string; text: string }[]>([]);
  // The team's notes wait behind one button: the 3D view stays clear until the person opens them.
  const [notesOpen, setNotesOpen] = useState(false);
  const [pinOpen, setPinOpen] = useState<string | null>(null);
  const [presence, setPresence] = useState<Presence[]>([]);
  const [agentFocus, setAgentFocus] = useState<string[]>([]);
  const specRef = useRef(spec);
  specRef.current = spec;
  const getSpec = useCallback(() => specRef.current, []);
  const roomRef = useRef(room);
  roomRef.current = room;
  const modeRef = useRef(mode);
  modeRef.current = mode;
  // the mode to go back to when the room is hidden again
  const modeBeforeRoom = useRef<ViewMode | null>(room.on ? loadViewMode() : null);
  const getRoom = useCallback(() => roomRef.current, []);
  /** Change the room. Showing it stands the camera in it; hiding it steps back out. */
  const changeRoom = useCallback(
    (next: RoomSettings) => {
      const clean = catalog?.room ? cleanRoom(next, catalog.room) : next;
      const was = roomRef.current.on;
      setRoomState(clean);
      storeRoom(clean);
      if (clean.on && !was) {
        // a picture of the room: nothing drawn over it; the mode comes back when the room is hidden
        modeBeforeRoom.current = modeRef.current;
        setModeState("view");
        setExploded(false);
        setCam((c) => ({ preset: "room", n: c.n + 1 }));
      } else if (!clean.on && was) {
        if (modeBeforeRoom.current) {
          setMode(modeBeforeRoom.current);
          modeBeforeRoom.current = null;
        }
        setCam((c) => (c.preset === "room" ? { preset: "persp", n: c.n + 1 } : c));
      }
    },
    [catalog, setMode],
  );

  const showPresence = useCallback((agent: string, label: string, ms: number) => {
    const until = ms === Infinity ? Infinity : Date.now() + ms;
    setPresence((all) => [...all.filter((p) => p.agent !== agent), { agent, label, until }]);
  }, []);
  useEffect(() => {
    const timed = presence.filter((p) => p.until !== Infinity);
    if (!timed.length) return;
    const wait = Math.min(...timed.map((p) => p.until)) - Date.now();
    const t = window.setTimeout(() => setPresence((all) => all.filter((p) => p.until > Date.now())), Math.max(50, wait));
    return () => window.clearTimeout(t);
  }, [presence]);

  const productOf = useCallback((id: string) => catalog?.options.find((o) => o.id === id)?.product, [catalog]);

  /** The team's work, mirrored into the editor and the 3D view as it happens. */
  const onAssistantEvent = useCallback(
    (e: ChatEvent) => {
      switch (e.type) {
        case "start":
          setAgentFocus([]);
          break;
        case "design": {
          const before = specRef.current.option;
          setSpec(e.spec);
          if (productOf(before) !== productOf(e.spec.option)) {
            resetView();
            setExploded(false);
            setPins([]);
            reframe("persp");
          } else {
            reframe();
          }
          showPresence(e.by, e.note || "Changed the design", 3500);
          break;
        }
        case "view":
          setCam((c) => ({ preset: PRESET_OF[e.view] ?? c.preset, n: c.n + 1 }));
          setExploded(e.exploded);
          setOpened(!!e.opened);
          setOpenOne(new Set());
          setSelected(null);
          setAgentFocus(e.highlight);
          if (e.step) {
            setStep(e.step - 1);
            openDetails("guide");
          } else {
            setTab((t) => (t === "guide" ? "design" : t));
          }
          break;
        case "room":
          changeRoom({ ...roomRef.current, ...e.room });
          break;
        case "team":
          setPins([]);
          setNotesOpen(false);
          setPinOpen(null);
          break;
        case "notes": {
          const stamp = Date.now();
          setPins((all) => [
            ...all.filter((p) => p.agent !== e.agent),
            ...e.notes.slice(0, 1).map((n, i) => ({ key: `${e.agent}-${stamp}-${i}`, agent: e.agent, part: n.part, text: n.text })),
          ]);
          break;
        }
        case "activity":
          showPresence(e.agent, e.label, e.status === "working" ? Infinity : e.status === "error" ? 6000 : 2500);
          break;
        case "done":
          setPresence((all) => all.map((p) => (p.until === Infinity ? { ...p, until: Date.now() + 1200 } : p)));
          break;
      }
    },
    [productOf, resetView, reframe, showPresence, openDetails, changeRoom],
  );

  const startedRef = useRef(started);
  startedRef.current = started;
  const hasDesign = useCallback(() => startedRef.current, []);
  const chat = useAssistant(getSpec, onAssistantEvent, getRoom, hasDesign);
  // Every change is a step that can be taken back; a whole reply of the design team is one step.
  const trail = useSpecHistory(spec, setSpec, chat.busy, !started);
  // a tap on a card, a fix or a button is a step of its own, however soon after the one before (only typing and
  // dragging run together into one step)
  const cut = trail.boundary;
  const tap = useCallback(
    (patch: Partial<DesignSpec>) => {
      cut();
      update(patch);
    },
    [cut, update],
  );
  putIn.current = tap;

  // ---- the guided path: step by step, with cards from the catalog --------------------------------
  const [guide, setGuide] = useState<Guide>(loadGuide);
  useEffect(() => saveGuide(guide), [guide]);
  const [picking, setPicking] = useState(false); // the gallery, opened again over a design
  const stepOrder = useMemo(() => (catalog?.steps ?? []).map((s) => s.id), [catalog]);
  // the steps this piece has something for; before there is a piece, all of them
  const pathSteps = useMemo(
    () => (catalog?.steps ?? []).filter((s) => !started || !option?.steps || option.steps.includes(s.id)),
    [catalog, option, started],
  );
  const stepNow = started ? stepFor(option, stepOrder, guide.step) : (stepOrder[0] ?? "piece");
  // Where the chat is not there (no access code, or not set up) the steps are the way through a piece: they need
  // no chat, so they stay on and cannot be hidden.
  const chatOff = !!chat.status && !chat.status.available;
  const guided = guide.on || chatOff;
  const showStep = guided && started && guide.view === "steps" && pathSteps.length > 0;
  const [stepData, setStepData] = useState<StepData | null>(null);
  // the design the cards were built for: until the cards of a new design arrive, the old ones are stale (their
  // prices and their "now" belong to the design before), so they are shown dimmed and cannot be tapped
  const [stepSpec, setStepSpec] = useState<DesignSpec | null>(null);
  const [stepError, setStepError] = useState(false);
  const [stepTry, setStepTry] = useState(0);
  const teamBusy = chat.busy;
  useEffect(() => {
    if (!showStep || teamBusy) return;
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      setStepError(false);
      retrying((signal) => fetchStep(spec, stepNow, signal), ctrl.signal).then(
        (data) => {
          setStepData(data);
          setStepSpec(spec);
        },
        (e) => {
          if (e.name !== "AbortError") setStepError(true);
        },
      );
    }, 120);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [spec, stepNow, showStep, teamBusy, stepTry]);
  const stepStale = stepData !== null && stepSpec !== spec;
  // A visit that was left in the chat view, where the chat is not there now: the steps are what can be used.
  useEffect(() => {
    if (chatOff) setGuide((g) => (g.view === "chat" ? { ...g, view: "steps" } : g));
  }, [chatOff]);
  const goStep = useCallback((id: string) => {
    setPicking(false);
    setGuide((g) => ({ ...g, on: true, view: "steps", step: id }));
  }, []);
  const toChat = useCallback(() => setGuide((g) => (g.view === "chat" ? g : { ...g, view: "chat" })), []);

  // ---- back and forward in the browser ---------------------------------------------------------------
  // Each step, the chat and the gallery of pieces is an entry of the tab's history: the browser's back button
  // (or a phone's back gesture) goes to the step before instead of leaving the designer. The design is not in
  // the history (undo is for that): the address always holds the design as it is now.
  const galleryOn = !started || picking;
  const navFirst = useRef(true);
  useEffect(() => {
    const first = navFirst.current;
    navFirst.current = false;
    record(window.history, { step: guide.step, view: guide.view, gallery: galleryOn }, first, location.href);
  }, [guide.step, guide.view, galleryOn]);
  const live = useRef({ started, spec, name });
  live.current = { started, spec, name };
  useEffect(() => {
    const onPop = (e: PopStateEvent) => {
      const { started: on, spec: now, name: called } = live.current;
      keepAddress(window.history, on ? encodeHash(now, called) : location.pathname + location.search);
      const n = navOf(e.state);
      if (!n) return;
      setGuide((g) => ({ ...g, on: n.view === "steps" ? true : g.on, step: n.step, view: n.view }));
      setPicking(n.gallery && on);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  /** Back to the piece from the gallery: the way it came where the gallery was opened over it. */
  const keepPiece = useCallback(() => {
    if (navOf(window.history.state)?.gallery && backInDesigner(window.history.state)) window.history.back();
    else setPicking(false);
  }, []);
  /** Where the path starts for a kind of furniture: its styles, or its size where it has one style only. */
  const firstStepOf = useCallback(
    (pid: string) => ((catalog?.options.filter((o) => o.product === pid).length ?? 0) > 1 ? "piece" : "size"),
    [catalog],
  );

  const previewChange = useCallback(
    (change: PartChange) => {
      if (!selected) return;
      previewCtrl.current?.abort();
      const ctrl = new AbortController();
      previewCtrl.current = ctrl;
      setPreviewBusy(true);
      fetchPartPreview(spec, selected, change, ctrl.signal).then(
        (pv) => {
          setPartPreview(pv);
          setPreviewBusy(false);
        },
        (e) => {
          if (e.name === "AbortError") return;
          setPreviewBusy(false);
          flash(String(e.message ?? e));
        },
      );
    },
    [spec, selected, flash],
  );
  const applyOption = useCallback(
    (o: PartOption) => {
      const first = o.summary.changes[0];
      setUndo({ spec, label: first ? `${first.label}: ${first.detail}` : "Changed" });
      cut();
      setSpec((s) => ({ ...s, ...o.patch }));
    },
    [spec, cut],
  );
  const partName = partInfo && partInfo.part.id === selected ? partInfo.part.name : null;
  const pickTurn = chat.pick;
  /** A tap on a choice card in the chat puts its change into the design; a tap on a card whose change is in it
   * already takes the change back. */
  const pickChoice = useCallback(
    (set: ChoiceSet, c: Choice) => {
      const on = patchIsIn(specRef.current, c.patch);
      const next = applyPatch(specRef.current, on ? c.revert : c.patch);
      cut();
      setSpec(next);
      pickTurn(set, set.choices.filter((x) => patchIsIn(next, x.patch)));
      if (!on) {
        setExploded(false);
        if (c.opened) setOpened(true);
        // light up what changed for a moment
        setAgentFocus(c.focus);
        window.setTimeout(() => setAgentFocus((f) => (f === c.focus ? [] : f)), 2600);
      }
    },
    [pickTurn, cut],
  );
  /** A tap on a card of a step: the design becomes the one the card shows (the server built exactly that one,
   * so its picture and price hold); the step's cards then follow the design. */
  const pickStep = useCallback(
    (c: Choice) => {
      cut();
      setSpec(c.spec);
      setExploded(false);
      if ("option" in c.patch) {
        resetView();
        reframe("persp");
        return;
      }
      if (c.opened) setOpened(true);
      setAgentFocus(c.focus);
      window.setTimeout(() => setAgentFocus((f) => (f === c.focus ? [] : f)), 2600);
    },
    [resetView, reframe, cut],
  );
  const askAboutPart = useCallback(() => {
    if (!selected || !partInfo || partInfo.part.id !== selected) return;
    const { name, group } = partInfo.part;
    const what = group.count > 1 ? `the ${group.many} (I picked the ${name.toLowerCase()})` : `the ${name.toLowerCase()}`;
    toChat();
    chat.send(
      `What would you change about ${what}? Suggest two or three options with what each does to the price and the ` +
        `checks, and don't change the design yet.`,
      { id: selected, name },
    );
  }, [selected, partInfo, chat, toChat]);
  // The owner of this server sees a link to the Quality page (ratings, criteria, eval runs).
  const [owner, setOwner] = useState(false);
  useEffect(() => {
    quality.me().then((m) => setOwner(m.owner && m.recording), () => setOwner(false));
  }, []);
  const agentById = useMemo(
    () => new Map<string, AgentInfo>((chat.status?.agents ?? []).map((a) => [a.id, a])),
    [chat.status],
  );

  /** Another style of the same product: keep what still fits, take the new style's defaults otherwise. */
  const setOption = useCallback(
    async (id: string) => {
      if (!catalog || !values) return;
      const o = catalog.options.find((x) => x.id === id)!;
      // styles that are different pieces (sideboard, wardrobe) start from their own sizes
      cut();
      if (catalog.products.find((p) => p.id === o.product)?.pieces) {
        setSpec({
          option: id, species: {}, prefs: values.prefs, finish: values.finish,
          hardware: Object.fromEntries(
            Object.entries(values.hardware).filter(([joint, hid]) => o.hardware?.[joint]?.includes(hid)),
          ),
        });
        resetView();
        reframe();
        return;
      }
      const sameRows = o.controls.includes("shelves") && within(o, "shelves", values.shelves);
      const cols = o.controls.includes("columns") && within(o, "columns", values.columns) ? values.columns : null;
      const kept: DesignSpec = {
        option: id,
        size_mark: values.size_mark !== null && o.size_marks.includes(values.size_mark) ? values.size_mark : null,
        length_mm: within(o, "length_mm", values.length_mm) ? values.length_mm : null,
        width_mm: within(o, "width_mm", values.width_mm) ? values.width_mm : null,
        height_mm: (o.controls.includes("height_mm") || (freeHeight(o) && freeHeight(option!)))
          && within(o, "height_mm", values.height_mm) ? values.height_mm : null,
        shelves: o.controls.includes("shelves") && within(o, "shelves", values.shelves) ? values.shelves : null,
        sit_on: o.controls.includes("sit_on") && option?.controls.includes("sit_on") ? values.sit_on : undefined,
        drawers: o.controls.includes("drawers") && within(o, "drawers", values.drawers) ? values.drawers : null,
        fronts: o.controls.includes("fronts") && values.fronts?.length && (cols ?? 1) === (values.columns ?? 1) ? values.fronts : null,
        columns: cols,
        inside: o.controls.includes("inside") && sameRows && (cols ?? 1) === (values.columns ?? 1) ? values.inside : null,
        finish: values.finish,
        drawer_width_mm: o.controls.includes("drawer_width_mm") ? values.drawer_width_mm : null,
        drawer_height_mm: o.controls.includes("drawer_height_mm") ? values.drawer_height_mm : null,
        drawer_align: o.controls.includes("drawer_align") ? values.drawer_align : null,
        drawer_insert: o.controls.includes("drawer_insert") ? values.drawer_insert : null,
        // drawers at the back and the ends come along where the new style has them too
        drawer_depth_mm: o.controls.includes("drawer_depth_mm") ? values.drawer_depth_mm : null,
        drawer_banks: o.controls.includes("drawer_banks") ? values.drawer_banks : [],
        compartments_mm: o.controls.includes("compartments_mm") && o.controls.includes("shelves") && within(o, "shelves", values.shelves)
          ? values.compartments_mm : null,
        // the play tray, where the new style has one (Frame play table: yes; Slab: no)
        tray: o.controls.includes("tray") ? values.tray : null,
        tray_compartments: o.controls.includes("tray") ? values.tray_compartments : null,
        rim_height_mm: o.controls.includes("tray") ? values.rim_height_mm : null,
        // a wall shelf keeps its wall, height and load; the number of fixings means something else in each style
        wall: o.controls.includes("wall") ? values.wall : null,
        mount_height_mm: o.controls.includes("mount_height_mm") && within(o, "mount_height_mm", values.mount_height_mm)
          ? values.mount_height_mm : null,
        shelf_load: o.controls.includes("shelf_load") ? values.shelf_load : null,
        supports: null,
        top_shape: values.top_shape && o.shapes?.includes(values.top_shape) ? values.top_shape : null,
        corner_radius_mm: values.top_shape && o.shapes?.includes(values.top_shape) ? values.corner_radius_mm : null,
        // own parts come along; any the new style cannot hold are left out and named, until switching back
        custom: values.custom,
        cutouts: values.cutouts,
        tier: values.tier,
        species: {},
        // a board thickness comes along where the new style lets the same part be chosen in it
        thickness: keepThickness(values.thickness, o),
        prefs: values.prefs,
        hardware: Object.fromEntries(
          Object.entries(values.hardware).filter(([joint, id]) => o.hardware?.[joint]?.includes(id)),
        ),
      };
      // Sizes that fit the old style can still not build in the new one (an open shelf 300 mm deep is too
      // shallow for the drawer of the shelf with fronts): then start from the new style's own sizes.
      let next = kept;
      try {
        const r = await fetchDesign(kept);
        if (!hasModel(r) && r.errors.length) {
          const fresh: DesignSpec = { option: id, tier: kept.tier, species: {}, prefs: kept.prefs, hardware: kept.hardware };
          const f = await fetchDesign(fresh);
          if (hasModel(f)) {
            next = fresh;
            flash("Sizes went back to this style's own, so it can be built.");
          }
        }
      } catch {
        // offline or a server error: keep what fits the limits and let the normal design request report it
      }
      cut();
      setSpec(next);
      resetView();
      reframe();
    },
    [catalog, values, option, resetView, reframe, flash, cut],
  );

  /** Another product: start from its first style with that style's defaults. */
  const setProduct = useCallback(
    (pid: string) => {
      if (!catalog || pid === option?.product) return;
      const first = catalog.options.find((o) => o.product === pid);
      if (!first) return;
      cut();
      setSpec({
        option: first.id,
        prefs: values?.prefs ?? [],
        finish: values?.finish,
        hardware: Object.fromEntries(
          Object.entries(values?.hardware ?? {}).filter(([joint, id]) => first.hardware?.[joint]?.includes(id)),
        ),
      });
      resetView();
      setExploded(false);
      reframe("persp");
    },
    [catalog, option, values, resetView, reframe, cut],
  );

  /** A piece picked from the gallery: that product's first style at its own sizes. */
  const startWith = useCallback(
    (pid: string) => {
      const first = catalog?.options.find((o) => o.product === pid);
      if (!first) return;
      setSpec({ option: first.id }); // a new object: the effect above takes it as the start, and undo has no step for it
      resetView();
      setExploded(false);
      reframe("persp");
      setGuide((g) => ({ ...g, view: "steps", step: firstStepOf(pid) }));
    },
    [catalog, resetView, reframe, firstStepOf],
  );
  /** Back to the gallery: nothing designed, an empty chat, the saved designs untouched. */
  const newDesign = useCallback(() => {
    const fresh: DesignSpec = { option: catalog?.options[0]?.id ?? "PT-A" };
    blank.current = fresh;
    trail.clear(fresh);
    chat.restore(undefined);
    setPins([]);
    setNotesOpen(false);
    setAgentFocus([]);
    setSpec(fresh);
    setPicking(false);
    setStepData(null);
    setStepSpec(null);
    setGuide((g) => ({ ...g, view: "steps", step: stepOrder[0] ?? "piece" }));
    setStarted(false);
    setName("");
    setSavedId(null);
    setSavedSnapshot("");
    setDetailsOpen(false);
    setDrawer(false);
    resetView();
    clearDraft();
    keepAddress(window.history, location.pathname + location.search);
  }, [catalog, trail, chat, resetView, stepOrder]);

  const good = isGood(result) ? result : null;
  const current = hasModel(result) ? result : null;

  // ---- saving -------------------------------------------------------------------------------
  const summaryOf = (r: ModelResult) =>
    `${r.spec?.top_shape === "round" ? `Ø ${r.dimensions.length_mm}` : `${r.dimensions.length_mm} × ${r.dimensions.width_mm}`} × ${r.dimensions.height_mm} mm · ${Array.from(
      new Set(Object.values(r.materials).map((m) => m.species_name)),
    ).join(" + ")}`;

  // named after the built design's own style, so a name never puts the new style's name on the old sizes
  // while the new design is still being built
  const defaultName = (r: ModelResult) => {
    const o = catalog?.options.find((x) => x.id === r.spec?.option) ?? option;
    const p = catalog?.products.find((x) => x.id === o?.product) ?? product;
    return r.spec?.top_shape === "round"
      ? `Round ${(p?.name ?? "design").toLowerCase()} Ø ${r.dimensions.length_mm}`
      : `${(p?.pieces ? o?.name : p?.name) ?? "Design"} ${r.dimensions.length_mm}×${
          o?.family === "carcass" ? r.dimensions.height_mm : r.dimensions.width_mm
        }`;
  };

  const save = useCallback(() => {
    if (!current || !started) return;
    const id = savedId ?? newId();
    const thumb = viewer.current?.snapshot(360, 240, 0.8);
    const entry: SavedDesign = {
      id,
      name: name.trim() || defaultName(current),
      spec: compactSpec(spec),
      savedAt: new Date().toISOString(),
      thumb,
      total: good?.purchase.totals.total,
      currency: good?.purchase.currency,
      summary: summaryOf(current) + (good ? "" : " · fails a check"),
      chat: chat.snapshot(),
    };
    setDesigns(putDesign(entry));
    setSavedId(id);
    setName(entry.name);
    setSavedSnapshot(JSON.stringify(compactSpec(spec)) + entry.name);
    flash(savedId ? "Changes saved" : "Saved to My designs");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, good, savedId, name, spec, flash, chat.snapshot, started]);

  const undoStep = useCallback(() => {
    if (trail.undo()) flash("Undone");
  }, [trail, flash]);
  const redoStep = useCallback(() => {
    if (trail.redo()) flash("Redone");
  }, [trail, flash]);

  const dirty = savedId !== null && savedSnapshot !== "" && savedSnapshot !== JSON.stringify(compactSpec(spec)) + name;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey)) return;
      const key = e.key.toLowerCase();
      if (key === "s") {
        e.preventDefault();
        save();
        return;
      }
      if (key !== "z" && key !== "y") return;
      // a text field keeps its own undo; the chat's box once its message is sent (empty) undoes the design, as
      // the person who just asked for a change and wants it back has the cursor there still
      const el = e.target as HTMLElement | null;
      const emptyBox = el?.tagName === "TEXTAREA" && (el as HTMLTextAreaElement).value === "";
      if (el && !emptyBox && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable)) return;
      e.preventDefault();
      if (key === "y" || e.shiftKey) redoStep();
      else undoStep();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save, undoStep, redoStep]);

  const share = async () => {
    const url = shareUrl(spec, name);
    try {
      await navigator.clipboard.writeText(url);
      flash("Link copied. Anyone with it opens this exact design.");
    } catch {
      window.prompt("Copy this link", url);
    }
  };

  const openDesign = (d: SavedDesign) => {
    trail.clear(d.spec);
    chat.restore(d.chat);
    setPins([]);
    setSpec(d.spec);
    setName(d.name);
    setSavedId(d.id);
    setSavedSnapshot(JSON.stringify(compactSpec(d.spec)) + d.name);
    setDrawer(false);
    resetView();
    reframe("persp");
  };

  // ---- exports --------------------------------------------------------------------------------
  const onCsv = () => {
    if (good) download(`${slug(name || good.title)}-shopping-list.csv`, shoppingCsv(good, name), "text/csv;charset=utf-8");
  };
  const onCopyCuts = async () => {
    if (!good) return;
    await navigator.clipboard.writeText(cutListText(good)).catch(() => undefined);
    flash("Cut list copied");
  };

  const makeManual = async () => {
    if (!good || manual) return;
    setManual({ done: 0, total: 1 });
    try {
      const pictures = await drawManualPictures(good, (done, total) => setManual({ done, total }));
      const pdf = await fetchManualPdf(good, name, pictures);
      download(`${slug(name || good.title)}-build-manual.pdf`, pdf);
      flash("Build manual downloaded");
    } catch (e) {
      flash(e instanceof Error ? e.message : "The PDF could not be made");
    } finally {
      setManual(null);
    }
  };

  // ---- checks ----------------------------------------------------------------------------------
  const checks = useMemo(() => result?.checks ?? [], [result]);
  const failing = useMemo(() => checks.filter((c) => c.status === "fail"), [checks]);
  const verdict = checks.length ? checkVerdict(checks) : null;
  const warnings = checks.filter((c) => c.status === "warn").length;
  const focusedCheck = tab === "checks" && checkFocus ? checks.find((c) => c.rule + c.title === checkFocus) : undefined;

  // ---- 3D view state --------------------------------------------------------------------------
  const guideStep = tab === "guide" && detailsOpen && good ? step : null;
  const view: ViewState = useMemo(() => {
    const st = good && guideStep !== null ? good.steps[guideStep] : null;
    if (st) {
      return {
        explode: st.explode,
        instant: false,
        show: new Set(st.show),
        focus: new Set(st.focus),
        fail: new Set<string>(),
        joints: new Set(st.joints),
        labels: true,
      };
    }
    const fail = new Set(failing.flatMap((c) => c.focus));
    // the parts a change in the part pane would touch: the whole group, and what else follows
    const touched = hoverFocus ?? partPreview?.options[0]?.summary.focus ?? [];
    return {
      explode: exploded ? 1 : 0,
      instant: false,
      show: null,
      focus: selected ? new Set([selected]) : new Set(focusedCheck?.focus ?? agentFocus),
      group: selected ? new Set(touched) : undefined,
      fail,
      joints: null,
      labels: focusedCheck ? focusedCheck.focus.length > 0 : !selected && agentFocus.length > 0,
      open: exploded ? 0 : opened ? 1 : 0,
      openOne: exploded ? undefined : openOne,
      play: playing && opened && !exploded,
    };
  }, [good, guideStep, exploded, selected, failing, focusedCheck, agentFocus, opened, playing, hoverFocus,
      partPreview, openOne]);

  // Drill holes in 3D: every hole in Holes, or the holes of the build step shown
  const holes = useMemo(() => {
    if (!good) return [];
    if (guideStep !== null) {
      const st = good.steps[guideStep];
      if (!st) return [];
      const show = st.show ? new Set(st.show) : null;
      return holeMarks([st]).filter((h) => !show || !h.spot.part || show.has(h.spot.part));
    }
    return mode === "holes" ? holeMarks(good.steps) : [];
  }, [good, guideStep, mode]);
  const holeFocus = useMemo(() => {
    const k = guideStep !== null ? (drillHover ?? drillPin) : null;
    return k ? new Set([k]) : null;
  }, [guideStep, drillHover, drillPin]);
  useEffect(() => {
    setDrillPin(null);
    setDrillHover(null);
  }, [guideStep]);

  /** Open or close one door, drawer or flap (its part's menu). Closing one of all open leaves the rest open. */
  const toggleOpen = useCallback(
    (mover: string, open: boolean) => {
      setPlaying(false);
      setExploded(false);
      if (opened) {
        if (open) return;
        setOpened(false);
        setOpenOne(new Set((model?.movers ?? []).map((m) => m.id).filter((id) => id !== mover)));
        return;
      }
      setOpenOne((s) => {
        const next = new Set(s);
        if (open) next.add(mover);
        else next.delete(mover);
        return next;
      });
    },
    [opened, model],
  );

  // ---- the build film ------------------------------------------------------------------------------
  const [film, setFilm] = useState<FilmPlayer | null>(null);
  const closeFilm = useCallback(() => {
    setFilm(null);
    reframe("persp");
  }, [reframe]);
  // it shows one design: a change ends it
  useEffect(() => setFilm(null), [good]);
  /** Show the piece being built, from the start or from one of the guide's steps. */
  const watchBuild = useCallback(
    async (from = 0) => {
      if (!good) return;
      const { buildFilm } = await import("./film/plan");
      const next = new FilmPlayer(buildFilm(good, wallMode(good.family ?? "") !== "none"));
      if (from > 0) next.seek(next.film.chapters[from]?.t0 ?? 0);
      if (DEBUG) Object.assign(window, { __fcFilm: next });
      setSelected(null);
      setHovered(null);
      setExploded(false);
      setOpened(false);
      setOpenOne(new Set());
      setPlaying(false);
      setPicking(false);
      if (window.matchMedia(PHONE).matches) setDetailsOpen(false);
      setFilm(next);
      reframe("persp");
    },
    [good, reframe],
  );
  const viewerPins: Pin[] = useMemo(
    () =>
      notesOpen && guideStep === null
        ? pins.map((p) => ({
            key: p.key, part: p.part, text: p.text, open: p.key === pinOpen,
            agent: agentById.get(p.agent) ?? FALLBACK_AGENT,
          }))
        : [],
    [pins, notesOpen, guideStep, agentById, pinOpen],
  );
  // A part clicked in the 3D view opens its own pane (not while a build step or a print is shown).
  const partOpen = !!selected && guideStep === null;
  // re-frame (keeping the direction) when the side panel narrows or widens the stage
  const frameKey = `${guideStep ?? "-"}|${view.explode}|${scale.people.join(",")}|${detailsOpen || partOpen ? "side" : "full"}`;

  // The room: what the 3D view draws, and whether the piece fits it (asked of the server, which keeps the rules).
  const roomFamily = model?.family ?? option?.family ?? "table";
  const roomProduct = option?.product ?? "";
  const look = useMemo(
    () => roomLook(room, catalog?.room, roomFamily, roomProduct),
    [room, catalog, roomFamily, roomProduct],
  );
  // People and everyday things for scale, each in its place; a storage bench's seat is not free while its lid is open
  const seatTaken = roomFamily === "seat" && (model?.movers ?? []).some((m) => m.id.startsWith("lid") && (opened || openOne.has(m.id)));
  const scaled = useMemo(
    () => (model && catalog && scale.people.length + scale.things.length > 0
      ? scalePlan(model, wishes(scale, catalog.size_marks, values?.size_mark), scale.things,
        { family: roomFamily, product: roomProduct, room: look, seatTaken })
      : null),
    [model, catalog, scale, values?.size_mark, roomFamily, roomProduct, look, seatTaken],
  );
  // While a handle is pulled the people stay as they are; they find their new places when it is let go.
  const lastScaled = useRef(scaled);
  if (!pulling) lastScaled.current = scaled;

  // ---- handles in the 3D view ------------------------------------------------------------------------
  // The guided Size step shows the sizes on the piece by itself (View would show it bare), until the person
  // says otherwise. In a room the piece is a picture: there the sizes come only when asked for.
  const sizing = showStep && stepNow === "size";
  const [bare, setBare] = useState(false);
  useEffect(() => setBare(false), [sizing]);
  const shownMode: ViewMode = mode === "view" && sizing && !bare && !room.on ? "sizes" : mode;
  const dims = shownMode === "sizes" || shownMode === "plan";
  const canPull = started && !picking && guideStep === null && !film && !exploded && !playing && !chat.busy && mode !== "holes";
  const grips: Grip[] = useMemo(() => {
    const built = hasModel(result) ? result : null;
    if (!canPull || !built?.spec || !option || !catalog || built.spec.option !== option.id) return [];
    const own = selected ? partGrips(built, option, built.spec, spec, selected) : [];
    // a drawer that stands open is not where its handles would be
    if (own.length) return opened || openOne.size ? own.filter((g) => !/place|width|height/.test(g.key)) : own;
    return sizeGrips(built, option, built.spec, catalog.size_marks);
  }, [canPull, result, option, catalog, spec, selected, opened, openOne]);
  // arrow keys on a handle: the next press goes on from the last one, whether its piece is there yet or not
  const nudged = useRef<{ key: string; value: number } | null>(null);
  useEffect(() => {
    nudged.current = null;
  }, [result]);
  const onPull: PullHandlers = useMemo(
    () => ({
      start: startPull,
      move: movePull,
      end: endPull,
      step: (g, by) => {
        const v = nudge(g, nudged.current?.key === g.key ? nudged.current.value : g.value, by);
        nudged.current = { key: g.key, value: v };
        update(g.patch(v));
      },
      tap: (g, at) => {
        if (!g.key.startsWith("part:")) openDimEdit(g.key, at);
      },
    }),
    [startPull, movePull, endPull, update, openDimEdit],
  );

  const pieceBox = useMemo(() => {
    if (!model) return null;
    let top = 0;
    for (const p of model.parts) top = Math.max(top, p.center[2] + p.size[2] / 2);
    return { length_mm: model.dimensions.length_mm, width_mm: model.dimensions.width_mm, top_mm: top || model.dimensions.height_mm };
  }, [model]);
  useEffect(() => {
    if (!room.on || !pieceBox) {
      setRoomFit(null);
      return;
    }
    const ctrl = new AbortController();
    const t = window.setTimeout(() => {
      fetchRoomFit(room, { family: roomFamily, product: roomProduct, ...pieceBox }, ctrl.signal).then(
        (r) => setRoomFit(r.fit),
        () => undefined, // the notes are a help, not a must: keep the last ones
      );
    }, 250);
    return () => {
      window.clearTimeout(t);
      ctrl.abort();
    };
  }, [room, pieceBox, roomFamily, roomProduct]);
  const savePicture = useCallback(() => {
    const url = viewer.current?.snapshot(2400, 1600, 0.92);
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug(name || (current ? defaultName(current) : "design"))}-room.jpg`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }, [name, current]);

  if (loadError && !catalog) {
    return (
      <div className="fatal">
        <h1>Can't reach the configurator backend</h1>
        <p>{loadError}</p>
        <p>
          Start it with <code>uv run fc serve</code> and reload this page.
        </p>
      </div>
    );
  }
  if (!catalog || !option || !values) return <div className="boot">Loading the catalog…</div>;

  const blocked = !!result && !result.ok;
  // nothing designed yet: the stage offers the kinds of furniture (the controls, once opened, show the piece)
  const showGallery = (!started || picking) && !detailsOpen;
  const review = () => {
    toChat();
    chat.send("Please look this design over with the team before I build it.");
  };
  const stepAt = pathSteps.findIndex((s) => s.id === stepNow);
  const buildFacts: BuildFacts | null =
    stepNow === stepOrder[stepOrder.length - 1]
      ? {
          ok: result ? result.ok : null,
          checks: checks.length,
          failing: failing.map((c) => c.title.toLowerCase()),
          total: good ? money(good.purchase.totals.total, good.purchase.currency) : null,
          work: good?.effort ? `${good.effort.work_h} h` : null,
          saved: !!savedId && !dirty,
          onGuide: () => openDetails("guide"),
          onWatch: () => void watchBuild(),
          onManual: makeManual,
          manual: manualLabel(manual, "PDF manual"),
          making: !!manual,
          onList: () => openDetails("materials"),
          onChecks: () => openDetails("checks"),
          onSave: save,
          onReview: chat.status?.available ? review : undefined,
        }
      : null;
  const mark = catalog.size_marks.find((m) => m.size_mark === values.size_mark);
  const total = good?.purchase.totals.total;
  const okTiers = result?.tiers.filter((t) => t.ok) ?? [];
  const pairable = option.family === "table" || option.family === "seat";
  // what the open toggle moves: drawers only, or doors and flaps too
  const movers = current?.movers ?? [];
  const canOpen = movers.length > 0;
  // a storage bench's lid, or the two halves of a play tray's lid (lid-front, lid-back)
  const isLid = (m: { id: string }) => m.id === "lid" || m.id.startsWith("lid-");
  const openWhat = movers.some(isLid)
    ? movers.every(isLid) ? "lid" : "lid and drawers"
    : movers.some((m) => m.kind === "hinge") ? "doors, flaps and drawers" : "drawers";
  const pairTitle = option.family === "seat" ? "Matching table height" : "Matching seat height";
  const tabs: [Tab, string][] = [
    ["design", "Adjust"],
    ["checks", "Checks"],
    ["materials", "Wood & price"],
    ["guide", "Build"],
  ];

  // What is drawn over the piece. The matching seat shows only in Plan.
  // A phone keeps these behind its "more" button, with the camera.
  const modeIcon = { view: IconEye, sizes: IconRuler, plan: IconPlan, holes: IconHoles };
  const pickMode = (m: ViewMode) => {
    setBare(m === "view");
    if (m === mode) return;
    if (m === "holes" && !exploded) {
      setExploded(true);
      setOpened(false);
      setOpenOne(new Set());
      setPlaying(false);
      explodedForHoles.current = true;
    } else if (m !== "holes" && explodedForHoles.current) {
      setExploded(false);
    }
    if (m !== "holes") explodedForHoles.current = false;
    setMode(m);
  };
  const sizeTools = (
    <>
      <div className="seg view-modes" role="radiogroup" aria-label="What to show">
        {VIEW_MODES.map((m) => {
          const Icon = modeIcon[m.id];
          return (
            <button
              key={m.id}
              role="radio"
              aria-checked={shownMode === m.id}
              className={shownMode === m.id ? "active" : ""}
              data-mode={m.id}
              title={m.title}
              onClick={() => pickMode(m.id)}
            >
              <Icon width={16} height={16} /> <span className="seg-label">{m.label}</span>
            </button>
          );
        })}
      </div>
    </>
  );
  const scaleMenu = (
    <ScaleMenu
      value={scale}
      onChange={setScale}
      sizeMarks={catalog.size_marks}
      designMark={values.size_mark}
      plan={scaled}
      scene={sceneFor(roomFamily, roomProduct, model?.seat_height_mm, movers.some((m) => m.kind === "hinge" && !isLid(m)) && (model?.dimensions.height_mm ?? 0) > 1500)}
      pair={mode === "plan" && pairable ? { on: pair, label: pairTitle, set: setPair } : undefined}
    />
  );
  const cameraTools = (
    <>
      <div className="seg small">
        {[...PRESETS, ...(look ? [{ id: "room" as const, label: "Room" }] : [])].map((p) => (
          <button key={p.id} className={cam.preset === p.id ? "active" : ""} onClick={() => reframe(p.id)}>
            {p.label}
          </button>
        ))}
      </div>
      <button className="toggle" onClick={() => reframe()} title="Fit to view">
        <IconReset width={16} height={16} />
      </button>
    </>
  );

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
            <rect x="3" y="9" width="26" height="4" rx="1.5" fill="#b7834f" />
            <rect x="6" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
            <rect x="22" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
          </svg>
          <div className="brand-name">Solid wood designer</div>
        </div>
        <input
          className="name"
          value={name}
          placeholder={current && started ? defaultName(current) : "Name this design"}
          onChange={(e) => setName(e.target.value)}
          aria-label="Design name"
        />
        <div className="undo-redo" role="group" aria-label="Undo and redo">
          <button className="icon-btn" onClick={undoStep} disabled={!trail.canUndo} aria-label="Undo" title="Undo (Ctrl/⌘ + Z)">
            <IconUndo />
          </button>
          <button className="icon-btn" onClick={redoStep} disabled={!trail.canRedo} aria-label="Redo" title="Redo (Ctrl/⌘ + Shift + Z)">
            <IconRedo />
          </button>
        </div>
        <div className="top-actions">
          {owner && (
            <a className="btn ghost" href="#/quality" aria-label="Quality">
              <IconChart /> <span className="btn-label">Quality</span>
            </a>
          )}
          <button className="btn ghost" onClick={() => setDrawer(true)} aria-label="My designs">
            <IconFolder /> <span className="btn-label">My designs</span>
            {designs.length > 0 && <span className="count">{designs.length}</span>}
          </button>
          <button className="btn ghost" onClick={share} aria-label="Share">
            <IconShare /> <span className="btn-label">Share</span>
          </button>
          <button className="btn primary" onClick={save} disabled={!current || !started} title="Ctrl/⌘ + S">
            {savedId && !dirty ? <IconCheck /> : <IconSave />}{" "}
            <span className="btn-label">{savedId ? (dirty ? "Save changes" : "Saved") : "Save"}</span>
          </button>
        </div>
      </header>

      <main
        className={
          "main" + (detailsOpen || partOpen ? " with-details" : "") + (partOpen ? " part-open" : "") +
          (showStep ? " stepping" : "") + (chatOff && showGallery && !started ? " start-no-chat" : "")
        }
      >
        <ChatPanel
          status={chat.status}
          turns={chat.turns}
          busy={chat.busy}
          onSend={(text, images) => {
            toChat();
            chat.send(text, partOpen && selected && partName ? { id: selected, name: partName } : undefined, images);
          }}
          rail={
            guided && pathSteps.length > 0 ? (
              <StepRail
                steps={pathSteps}
                active={showStep || !started ? stepNow : null}
                chat={started ? stepNow : null}
                disabled={!started}
                onStep={goStep}
                onChat={toChat}
              />
            ) : undefined
          }
          panelKey={showStep ? stepNow : undefined}
          panel={
            showStep ? (
              <StepPanel
                data={stepData && stepData.step === stepNow ? stepData : null}
                title={pathSteps[stepAt]?.title ?? ""}
                number={stepAt + 1}
                count={pathSteps.length}
                spec={spec}
                busy={chat.busy}
                stale={stepStale}
                failed={stepError}
                onRetry={() => setStepTry((n) => n + 1)}
                prev={pathSteps[stepAt - 1] ?? null}
                next={pathSteps[stepAt + 1] ?? null}
                build={buildFacts}
                onPick={pickStep}
                onGo={goStep}
                onGallery={stepAt === 0 ? () => setPicking(true) : undefined}
                onAll={() => openDetails("design")}
                onHide={chatOff ? undefined : () => setGuide((g) => ({ ...g, on: false, view: "chat" }))}
              />
            ) : undefined
          }
          onGuide={guided || pathSteps.length === 0 ? undefined : () => setGuide((g) => ({ ...g, on: true, view: "steps" }))}
          onSteps={chatOff && started && pathSteps.length > 0 ? () => goStep(stepNow) : undefined}
          about={partOpen ? partName : null}
          onClearAbout={() => setSelected(null)}
          onStop={chat.stop}
          onReset={() => {
            chat.reset();
            setPins([]);
            setNotesOpen(false);
            setAgentFocus([]);
          }}
          onManual={() => openDetails("design")}
          onRate={chat.rate}
          spec={spec}
          onPick={pickChoice}
          onRevert={(before) => {
            cut();
            setSpec(before);
            flash("Back to the design before that reply. Undo brings it back.");
          }}
        />
        <div className={"stage" + (showGallery ? " gallery-open" : "") + (film ? " filming" : "") + (pulling ? " pulling" : "") + (slow && !showGallery ? " updating" : "")} ref={stageRef}>
          {showGallery ? (
            <Gallery
              products={catalog.products}
              chat={!!chat.status?.available}
              busy={chat.busy}
              onPick={(pid) => {
                if (!started) return startWith(pid);
                setPicking(false);
                if (pid === option.product) return;
                setProduct(pid);
                setGuide((g) => ({ ...g, view: "steps", step: firstStepOf(pid) }));
              }}
              keep={started ? (product?.noun ?? "piece") : undefined}
              onKeep={keepPiece}
            />
          ) : model ? (
            <Viewer
              ref={viewer}
              result={model}
              product={model.family ?? option.family}
              connections={catalog.connections}
              view={view}
              dims={dims}
              pair={pair && mode === "plan"}
              tips={mode === "plan"}
              hovered={hovered}
              selected={selected}
              onHover={setHovered}
              onSelect={setSelected}
              stale={blocked && !current}
              camera={cam}
              frameKey={frameKey}
              insetTop={film ? 0 : inset}
              insetBottom={film ? FILM_FOOT : Math.max(insetBottom, alertFoot)}
              pins={viewerPins}
              scale={lastScaled.current}
              onPerson={(k) => setScale({ ...scale, standing: scale.standing.includes(k) ? scale.standing.filter((x) => x !== k) : [...scale.standing, k] })}
              scaleLabels={mode === "plan" ? "all" : dims ? "people" : null}
              room={look}
              editableDims={Object.keys(dimFields).join(",")}
              onDimEdit={openDimEdit}
              holes={holes}
              holeFocus={holeFocus}
              onToggleOpen={guideStep === null ? toggleOpen : undefined}
              film={film}
              grips={grips}
              gripsSoft={!dims && !selected}
              pull={pull}
              onPull={onPull}
            />
          ) : (
            <div className="stage-empty">{blocked ? "" : `Building your ${product?.noun ?? "design"}…`}</div>
          )}

          {film && !showGallery && (
            <FilmBar
              player={film}
              onRead={(i) => {
                closeFilm();
                setStep(i);
                openDetails("guide");
              }}
              onClose={closeFilm}
            />
          )}
          <div className="stage-tools">
            <div className="seg" role="radiogroup" aria-label="View">
              <button
                role="radio"
                aria-checked={!exploded && !(opened && canOpen)}
                className={!exploded && !(opened && canOpen) ? "active" : ""}
                onClick={() => {
                  setExploded(false);
                  setOpened(false);
                  setOpenOne(new Set());
                  setPlaying(false);
                  explodedForHoles.current = false;
                }}
                disabled={guideStep !== null}
              >
                <IconCube width={16} height={16} /> <span className="seg-label">Assembled</span>
              </button>
              {canOpen && (
                <button
                  role="radio"
                  aria-checked={opened && !exploded}
                  className={opened && !exploded ? "active" : ""}
                  onClick={() => {
                    setOpened(true);
                    setOpenOne(new Set());
                    setExploded(false);
                    explodedForHoles.current = false;
                  }}
                  title={`Open the ${openWhat}`}
                  disabled={guideStep !== null}
                >
                  <IconDrawer width={16} height={16} /> <span className="seg-label">Open</span>
                </button>
              )}
              <button
                role="radio"
                aria-checked={exploded}
                className={exploded ? "active" : ""}
                onClick={() => {
                  setExploded(true);
                  setOpened(false);
                  setOpenOne(new Set());
                  setPlaying(false);
                  explodedForHoles.current = false;
                }}
                disabled={guideStep !== null}
              >
                <IconExplode width={16} height={16} /> <span className="seg-label">Exploded</span>
              </button>
            </div>
            {canOpen && opened && !exploded && guideStep === null && (
              <button
                className={"toggle" + (playing ? " on" : "")}
                onClick={() => setPlaying(!playing)}
                title={playing ? "Stop the motion" : `Show the ${openWhat} opening and closing`}
                aria-pressed={playing}
              >
                {playing ? <IconPause width={16} height={16} /> : <IconPlay width={16} height={16} />}
              </button>
            )}
            {!phone && sizeTools}
            {scaleMenu}
            {catalog.room && (
              <RoomMenu
                value={room}
                onChange={changeRoom}
                info={catalog.room}
                family={roomFamily}
                product={roomProduct}
                fit={roomFit}
                onEyeLevel={() => {
                  setExploded(false);
                  reframe("room");
                }}
                onPicture={savePicture}
              />
            )}
            {guideStep === null && (
              <TeamNotes
                notes={pins}
                agents={agentById}
                open={notesOpen}
                active={pinOpen}
                onOpen={(o) => {
                  setNotesOpen(o);
                  setPinOpen(null);
                  if (o) setSelected(null);
                }}
                onActive={setPinOpen}
              />
            )}
            {phone && (
              <div className="more-tools">
                <button
                  className={"toggle" + (moreTools ? " on" : "")}
                  onClick={() => setMoreTools(!moreTools)}
                  aria-expanded={moreTools}
                  aria-label="More view tools"
                  title="More view tools"
                >
                  <IconMore width={18} height={18} />
                </button>
                {moreTools && (
                  <div className="more-items">
                    {sizeTools}
                    {cameraTools}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="stage-cams" role="group" aria-label="Camera">
            {!phone && cameraTools}
            {!detailsOpen && (
              <button className="btn details-btn" onClick={() => openDetails()}>
                Details
              </button>
            )}
          </div>

          {dimEdit && dimFields[dimEdit.key] && !pulling && !showGallery && guideStep === null && (
            <DimEditor key={dimEdit.key} field={dimFields[dimEdit.key]} x={dimEdit.x} y={dimEdit.y} onClose={closeDimEdit} />
          )}

          {designError && !busy && !pulling && !showGallery && (
            <div className="stage-alert" role="alert" ref={alertRef}>
              <IconWarn />
              <div>
                <b>The 3D view could not be updated to your last change.</b>
                <p>
                  {designError}. What you see is the design before it.{" "}
                  <button className="link" onClick={() => setDesignTry((n) => n + 1)}>
                    Try again
                  </button>
                </p>
              </div>
            </div>
          )}
          {!designError && !pulling && blocked && failing.length > 0 && (
            <div className="stage-alert fail" ref={alertRef}>
              <IconWarn />
              <div>
                <b>
                  Not safe to build like this: {failing.map((c) => c.title.toLowerCase()).join(", ")}
                </b>
                {failing.map((c) => (
                  <p key={c.rule + c.title}>
                    {c.summary}
                    {c.fix && <span className="alert-fix"> {c.fix}</span>}
                  </p>
                ))}
                {fixes.length > 0 && (
                  <p className="alert-fixes">
                    <span>Fix it with one tap:</span>
                    {fixes.map((f) => (
                      <button key={f.label} className="fix-btn" onClick={() => tap(f.patch)}>
                        {f.label}
                        {f.total !== null && <small>{money(f.total, f.currency)}</small>}
                      </button>
                    ))}
                  </p>
                )}
                <p className="alert-actions">
                  {okTiers.length > 0 && (
                    <>
                      Passes in:{" "}
                      {okTiers.map((t) => (
                        <button key={t.id} className="link" onClick={() => tap({ tier: t.id, species: {} })}>
                          {t.label} ({money(t.total, good?.purchase.currency ?? "CHF")})
                        </button>
                      ))}
                    </>
                  )}
                  {(tab !== "checks" || !detailsOpen) && (
                    <button className="link" onClick={() => openDetails("checks")}>
                      See all checks
                    </button>
                  )}
                </p>
              </div>
            </div>
          )}
          {!designError && !pulling && blocked && failing.length === 0 && (
            <div className="stage-alert" ref={alertRef}>
              <IconWarn />
              <div>
                <b>This combination can't be built from standard parts.</b>
                {result!.errors.map((e, i) => (
                  <p key={i}>{e}</p>
                ))}
                {fixes.length > 0 && (
                  <p className="alert-fixes">
                    <span>Fix it with one tap:</span>
                    {fixes.map((f) => (
                      <button key={f.label} className="fix-btn" onClick={() => tap(f.patch)}>
                        {f.label}
                        {f.total !== null && <small>{money(f.total, f.currency)}</small>}
                      </button>
                    ))}
                  </p>
                )}
                {okTiers.length > 0 && (
                  <p>
                    Works in:{" "}
                    {okTiers.map((t) => (
                      <button key={t.id} className="link" onClick={() => tap({ tier: t.id, species: {} })}>
                        {t.label} ({money(t.total, "CHF")})
                      </button>
                    ))}
                  </p>
                )}
              </div>
            </div>
          )}

          {good && guideStep !== null && (
            <div className="stage-step">
              <span className="step-n">{step + 1}</span>
              <div>
                <div className="stage-step-title">{good.steps[step]?.title}</div>
                <div className="stage-step-sub">
                  Step {step + 1} of {good.steps.length}
                </div>
              </div>
              <button className="btn ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>
                Back
              </button>
              <button className="btn primary" disabled={step >= good.steps.length - 1} onClick={() => setStep(step + 1)}>
                Next
              </button>
            </div>
          )}

          {presence.length > 0 && (() => {
            // one line, however many are at work: who is busy, and what the latest of them is doing
            const working = presence.filter((p) => p.until === Infinity);
            const shown = working.length ? working : presence.slice(-1);
            const lead = shown[shown.length - 1];
            const a = agentById.get(lead.agent) ?? FALLBACK_AGENT;
            return (
              <div className="presence" aria-live="polite">
                <div className={"presence-chip" + (working.length ? " working" : "")} style={{ ["--agent" as string]: a.color }}>
                  <span className="presence-avatars">
                    {shown.map((p) => (
                      <AgentAvatar key={p.agent} agent={agentById.get(p.agent) ?? FALLBACK_AGENT} size={18} busy={p.until === Infinity} />
                    ))}
                  </span>
                  <b>{shown.length > 1 ? "Design team" : a.name}</b>
                  <span>{shown.length > 1 ? `${shown.length} looking at the design` : lead.label}</span>
                </div>
              </div>
            );
          })()}

          {current && guideStep === null && (
            <div className="stage-summary">
              {mark && <span className="dot" style={{ background: MARK_COLOURS[mark.colour] ?? "#ccc" }} />}
              <span className="summary-dims">
                {current.spec?.top_shape === "round"
                  ? `Ø ${current.dimensions.length_mm} × ${current.dimensions.height_mm} mm`
                  : `${current.dimensions.length_mm} × ${current.dimensions.width_mm} × ${current.dimensions.height_mm} mm`}
              </span>
              <span className="sep" />
              <span className="summary-wood">
                {Array.from(new Set(Object.values(current.materials).map((m) => m.species_name))).join(" + ")}
              </span>
              {total !== undefined && (
                <>
                  <span className="sep" />
                  <button className="summary-price" onClick={() => openDetails("materials")} title="Wood, cost levels and shopping list">
                    {money(total, good?.purchase.currency)}
                  </button>
                </>
              )}
              {verdict && (
                <button className={"check-chip " + verdict.status} onClick={() => openDetails("checks")} title="Open the checks">
                  <StatusIcon status={verdict.status} size={14} />
                  <span>
                    {verdict.status === "fail" ? (
                      verdict.text
                    ) : warnings ? (
                      <>
                        <span className="chip-long">Checks passed · {warnings} to watch</span>
                        <span className="chip-short">{warnings} to watch</span>
                      </>
                    ) : (
                      <>
                        <span className="chip-long">Checks passed</span>
                        <span className="chip-short">Passed</span>
                      </>
                    )}
                  </span>
                </button>
              )}
              {good && (
                <button className="summary-build" onClick={() => openDetails("guide")}>
                  How to build it
                </button>
              )}
              {good && (
                <button className="summary-watch" onClick={() => void watchBuild()} title="Watch it being built, step by step" aria-label="Watch it being built">
                  <IconPlay width={14} height={14} /> <span className="btn-label">Watch</span>
                </button>
              )}
              {busy && (
                <span className="summary-busy" role="status">
                  <span className="spinner" aria-hidden />
                  <span className={slow ? "busy-text" : "sr-only"}>
                    {slow && retryingDesign ? "The server is slow, trying again…" : "Updating…"}
                  </span>
                </span>
              )}
            </div>
          )}
          <div className="stage-hint">Drag to turn · Pull a round handle to resize · Click or right-click a part</div>
        </div>

        {partOpen && selected && (
          <aside className="side part-side" aria-label="Selected part" ref={sheetRef}>
            <PartPanel
              partId={selected}
              info={partInfo && partInfo.part.id === selected ? partInfo : null}
              stale={busy}
              error={partError}
              preview={partPreview}
              previewBusy={previewBusy}
              canAsk={!!chat.status?.available && !chat.busy}
              undo={undo?.label ?? null}
              onPreview={previewChange}
              onApply={applyOption}
              onCancel={() => {
                setPartPreview(null);
                setHoverFocus(null);
              }}
              onHover={setHoverFocus}
              onClose={() => setSelected(null)}
              onAsk={askAboutPart}
              onUndo={() => {
                cut();
                if (undo) setSpec(undo.spec);
                setUndo(null);
              }}
            />
          </aside>
        )}
        {detailsOpen && !partOpen && (
        <aside className="side" aria-label="Details">
          <nav className="tabs" role="tablist">
            {tabs.map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>
                {label}
                {id === "checks" && verdict && (
                  <span className={"tab-dot " + verdict.status} aria-label={verdict.text} />
                )}
                {id === "materials" && total !== undefined && <span className="tab-badge">{Math.round(total)}</span>}
              </button>
            ))}
            <button className="tabs-close" onClick={() => setDetailsOpen(false)} aria-label="Close details" title="Close">
              <IconClose width={16} height={16} />
            </button>
          </nav>
          <div className="side-scroll">
            {tab === "design" && (
              <DesignPanel
                catalog={catalog}
                option={option}
                values={values}
                result={result}
                hardware={hardware}
                update={update}
                setOption={setOption}
                setProduct={setProduct}
              />
            )}
            {tab === "checks" && (
              <ChecksPanel catalog={catalog} result={result} focus={checkFocus} setFocus={setCheckFocus} />
            )}
            {tab === "materials" && (
              <MaterialsPanel
                catalog={catalog}
                option={option}
                result={result}
                good={good}
                spec={spec}
                update={update}
                onCsv={onCsv}
                onCopyCuts={onCopyCuts}
              />
            )}
            {tab === "guide" &&
              (good ? (
                <GuidePanel
                  catalog={catalog} good={good} step={step} setStep={setStep} onManual={makeManual} manual={manual}
                  onWatch={() => void watchBuild()}
                  onReview={chat.status?.available
                    ? review : undefined}
                  reviewBusy={chat.busy}
                  drillFocus={{ hot: drillHover, pinned: drillPin, onHover: setDrillHover, onPin: setDrillPin }}
                />
              ) : (
                <div className="panel-body">
                  <p className="fine">
                    {failing.length
                      ? "This design fails a check, so there is no build guide yet. The Checks tab says what to change."
                      : "Fix the design first: a guide is only written for designs that can be built."}
                  </p>
                </div>
              ))}
          </div>
        </aside>
        )}
      </main>

      {drawer && (
        <DesignsDrawer
          designs={designs}
          currentId={savedId}
          onOpen={openDesign}
          onDuplicate={(d) => {
            const copy = { ...d, id: newId(), name: `${d.name} (copy)`, savedAt: new Date().toISOString() };
            setDesigns(putDesign(copy));
          }}
          onDelete={(d) => {
            setDesigns(deleteDesign(d.id));
            if (d.id === savedId) setSavedId(null);
          }}
          onExport={(d) => download(`${slug(d.name)}.design.json`, designFile(d.name, d.spec))}
          onImport={async (f) => {
            try {
              const d = await readDesignFile(f);
              trail.clear(d.spec);
              setSpec(d.spec);
              setName(d.name);
              setSavedId(null);
              setDrawer(false);
              resetView();
              reframe("persp");
              flash(`Imported “${d.name || "design"}”. Press Save to keep it.`);
            } catch (e) {
              flash(String((e as Error).message));
            }
          }}
          onNew={newDesign}
          onClose={() => setDrawer(false)}
        />
      )}
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
