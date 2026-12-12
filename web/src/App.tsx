import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchCatalog, fetchDesign } from "./api";
import { money, shoppingCsv } from "./exporters";
import {
  compactSpec, decodeHash, deleteDesign, designFile, download, encodeHash, listDesigns, loadDraft, newId,
  putDesign, readDesignFile, shareUrl, slug, storeDraft, type SavedDesign,
} from "./storage";
import type { ViewState } from "./three/TableModel";
import { Viewer, type ViewerHandle } from "./three/Viewer";
import { isGood, type CatalogInfo, type DesignResult, type DesignSpec, type GoodResult } from "./types";
import { DesignPanel, MARK_COLOURS, type Values } from "./ui/DesignPanel";
import { DesignsDrawer } from "./ui/DesignsDrawer";
import { GuidePanel } from "./ui/GuidePanel";
import {
  IconChair, IconCheck, IconCube, IconExplode, IconFolder, IconReset, IconRuler, IconSave, IconShare, IconWarn,
} from "./ui/icons";
import { MaterialsPanel } from "./ui/MaterialsPanel";
import { PrintManual } from "./ui/PrintManual";

type Tab = "design" | "materials" | "guide";

const nextFrame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));
const frames = async (n: number) => {
  for (let i = 0; i < n; i++) await nextFrame();
};

function initialState(): { spec: DesignSpec; name: string; savedId: string | null } {
  const fromLink = decodeHash(location.hash);
  if (fromLink) return { spec: fromLink.spec, name: fromLink.name, savedId: null };
  const draft = loadDraft();
  if (draft?.spec?.option) return draft;
  return { spec: { option: "PT-A" }, name: "", savedId: null };
}

export default function App() {
  const init = useMemo(initialState, []);
  const [catalog, setCatalog] = useState<CatalogInfo | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [spec, setSpec] = useState<DesignSpec>(init.spec);
  const [name, setName] = useState(init.name);
  const [savedId, setSavedId] = useState<string | null>(init.savedId);
  const [savedSnapshot, setSavedSnapshot] = useState<string>(() => {
    const d = init.savedId ? listDesigns().find((x) => x.id === init.savedId) : undefined;
    return d ? JSON.stringify(compactSpec(d.spec)) + d.name : "";
  });
  const [result, setResult] = useState<DesignResult | null>(null);
  const [good, setGood] = useState<GoodResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<Tab>("design");
  const [step, setStep] = useState(0);
  const [exploded, setExploded] = useState(false);
  const [dims, setDims] = useState(true);
  const [seat, setSeat] = useState(true);
  const [hovered, setHovered] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [designs, setDesigns] = useState<SavedDesign[]>(() => listDesigns());
  const [toast, setToast] = useState<string | null>(null);
  const [resetKey, setResetKey] = useState(0);
  const [printing, setPrinting] = useState(false);
  const [capture, setCapture] = useState<{ step: number | null; instant: boolean } | null>(null);
  const [printData, setPrintData] = useState<{ cover: string; images: string[] } | null>(null);
  const viewer = useRef<ViewerHandle>(null);

  useEffect(() => {
    fetchCatalog().then(setCatalog, (e) => setLoadError(String(e.message ?? e)));
  }, []);

  // Live design: debounce input changes, cancel stale requests.
  useEffect(() => {
    if (!catalog) return;
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      setBusy(true);
      fetchDesign(spec, ctrl.signal)
        .then((r) => {
          setResult(r);
          if (isGood(r)) setGood(r);
          setBusy(false);
        })
        .catch((e) => {
          if (e.name !== "AbortError") {
            setLoadError(String(e.message ?? e));
            setBusy(false);
          }
        });
    }, 90);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [spec, catalog]);

  // Autosave the draft and keep the address bar a shareable link.
  useEffect(() => {
    storeDraft({ spec, name, savedId });
    history.replaceState(null, "", encodeHash(spec, name));
  }, [spec, name, savedId]);

  const toastTimer = useRef<number | undefined>(undefined);
  const flash = useCallback((msg: string) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2600);
  }, []);

  const option = catalog?.options.find((o) => o.id === spec.option) ?? catalog?.options[0];
  const values: Values | null = useMemo(() => {
    if (!option) return null;
    const resolved = result && result.spec.option === option.id ? result.spec : null;
    return {
      option: option.id,
      size_mark: spec.size_mark ?? resolved?.size_mark ?? option.defaults.size_mark,
      length_mm: spec.length_mm ?? resolved?.length_mm ?? option.defaults.length_mm,
      width_mm: spec.width_mm ?? resolved?.width_mm ?? option.defaults.width_mm,
      tier: spec.tier ?? resolved?.tier ?? option.defaults.tier,
      leg_section_mm: spec.leg_section_mm ?? null,
      leg_inset_mm: spec.leg_inset_mm ?? resolved?.leg_inset_mm ?? option.defaults.leg_inset_mm,
      species: spec.species ?? {},
    };
  }, [option, spec, result]);

  const update = useCallback((patch: Partial<DesignSpec>) => setSpec((s) => ({ ...s, ...patch })), []);

  const setOption = useCallback(
    (id: string) => {
      if (!catalog || !values) return;
      const o = catalog.options.find((x) => x.id === id)!;
      const within = (v: number, k: string) => v >= o.limits[k][0] && v <= o.limits[k][1];
      setSpec({
        option: id,
        size_mark: o.size_marks.includes(values.size_mark) ? values.size_mark : null,
        length_mm: within(values.length_mm, "length_mm") ? values.length_mm : null,
        width_mm: within(values.width_mm, "width_mm") ? values.width_mm : null,
        tier: values.tier,
        species: {},
      });
      setStep(0);
      setSelected(null);
    },
    [catalog, values],
  );

  // ---- saving -------------------------------------------------------------------------------
  const summaryOf = (r: GoodResult) =>
    `${r.dimensions.length_mm} × ${r.dimensions.width_mm} mm · ${Object.values(r.materials)
      .map((m) => m.species_name)
      .filter((v, i, a) => a.indexOf(v) === i)
      .join(" + ")}`;

  const save = useCallback(() => {
    if (!good) return;
    const id = savedId ?? newId();
    const thumb = viewer.current?.snapshot(360, 240, 0.8);
    const entry: SavedDesign = {
      id,
      name: name.trim() || `Play table ${good.dimensions.length_mm}×${good.dimensions.width_mm}`,
      spec: compactSpec(spec),
      savedAt: new Date().toISOString(),
      thumb,
      total: good.purchase.totals.total,
      currency: good.purchase.currency,
      summary: summaryOf(good),
    };
    setDesigns(putDesign(entry));
    setSavedId(id);
    setName(entry.name);
    setSavedSnapshot(JSON.stringify(compactSpec(spec)) + entry.name);
    flash(savedId ? "Changes saved" : "Saved to My designs");
  }, [good, savedId, name, spec, flash]);

  const dirty = savedId !== null && savedSnapshot !== "" && savedSnapshot !== JSON.stringify(compactSpec(spec)) + name;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        save();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [save]);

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
    setSpec(d.spec);
    setName(d.name);
    setSavedId(d.id);
    setSavedSnapshot(JSON.stringify(compactSpec(d.spec)) + d.name);
    setDrawer(false);
    setStep(0);
    setResetKey((k) => k + 1);
  };

  // ---- exports --------------------------------------------------------------------------------
  const onCsv = () => {
    if (good) download(`${slug(name)}-shopping-list.csv`, shoppingCsv(good, name), "text/csv;charset=utf-8");
  };
  const onCopyCuts = async () => {
    if (!good) return;
    const text = good.purchase.pieces
      .map(
        (pc) =>
          `${pc.name}:\n` +
          pc.parts
            .map((id) => {
              const x = good.parts.find((p) => p.id === id)!;
              return x.role === "top"
                ? `  ${x.label}  ${Math.round(x.length_mm)} x ${Math.round(x.width_mm)} mm`
                : `  ${x.label}  ${Math.round(x.length_mm)} mm`;
            })
            .join("\n"),
      )
      .join("\n");
    await navigator.clipboard.writeText(text).catch(() => undefined);
    flash("Cut list copied");
  };

  const printManual = async () => {
    if (!good || printing) return;
    setPrinting(true);
    setResetKey((k) => k + 1);
    setCapture({ step: null, instant: true });
    await frames(6);
    const cover = viewer.current?.snapshot(1400, 900) ?? "";
    const images: string[] = [];
    for (let i = 0; i < good.steps.length; i++) {
      setCapture({ step: i, instant: true });
      await frames(5);
      images.push(viewer.current?.snapshot(1000, 700) ?? "");
    }
    setCapture(null);
    setPrintData({ cover, images });
    await frames(3);
    window.print();
    setPrinting(false);
  };
  useEffect(() => {
    const after = () => setPrintData(null);
    window.addEventListener("afterprint", after);
    return () => window.removeEventListener("afterprint", after);
  }, []);

  // ---- 3D view state --------------------------------------------------------------------------
  const view: ViewState = useMemo(() => {
    const guideStep = capture ? capture.step : tab === "guide" ? step : null;
    const st = good && guideStep !== null ? good.steps[guideStep] : null;
    if (st) {
      return {
        explode: st.explode,
        instant: !!capture?.instant,
        show: new Set(st.show),
        focus: new Set(st.focus),
        joints: new Set(st.joints),
        labels: true,
      };
    }
    return {
      explode: capture ? 0 : exploded ? 1 : 0,
      instant: !!capture?.instant,
      show: null,
      focus: selected ? new Set([selected]) : new Set(),
      joints: null,
      labels: false,
    };
  }, [good, tab, step, exploded, selected, capture]);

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

  const failed = result && !result.ok;
  const mark = catalog.size_marks.find((m) => m.size_mark === values.size_mark);
  const total = good?.purchase.totals.total;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden>
            <rect x="3" y="9" width="26" height="4" rx="1.5" fill="#b7834f" />
            <rect x="6" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
            <rect x="22" y="13" width="4" height="14" rx="1.5" fill="#9c6c3c" />
          </svg>
          <div>
            <div className="brand-name">Play table</div>
            <div className="brand-sub">Solid wood · build it yourself</div>
          </div>
        </div>
        <input
          className="name"
          value={name}
          placeholder="Name this design"
          onChange={(e) => setName(e.target.value)}
          aria-label="Design name"
        />
        <div className="top-actions">
          <button className="btn ghost" onClick={() => setDrawer(true)} aria-label="My designs">
            <IconFolder /> <span className="btn-label">My designs</span>
            {designs.length > 0 && <span className="count">{designs.length}</span>}
          </button>
          <button className="btn ghost" onClick={share} aria-label="Share">
            <IconShare /> <span className="btn-label">Share</span>
          </button>
          <button className="btn primary" onClick={save} disabled={!good} title="Ctrl/⌘ + S">
            {savedId && !dirty ? <IconCheck /> : <IconSave />}{" "}
            <span className="btn-label">{savedId ? (dirty ? "Save changes" : "Saved") : "Save"}</span>
          </button>
        </div>
      </header>

      <main className="main">
        <div className="stage">
          {good ? (
            <Viewer
              ref={viewer}
              result={good}
              view={view}
              dims={dims && !capture}
              seat={seat && !capture}
              hovered={hovered}
              selected={selected}
              onHover={setHovered}
              onSelect={setSelected}
              stale={!!failed}
              resetKey={resetKey}
            />
          ) : (
            <div className="stage-empty">{failed ? "" : "Building your table…"}</div>
          )}

          <div className="stage-tools">
            <div className="seg">
              <button className={!exploded ? "active" : ""} onClick={() => setExploded(false)} disabled={tab === "guide"}>
                <IconCube width={16} height={16} /> Assembled
              </button>
              <button className={exploded ? "active" : ""} onClick={() => setExploded(true)} disabled={tab === "guide"}>
                <IconExplode width={16} height={16} /> Exploded
              </button>
            </div>
            <button className={"toggle" + (dims ? " on" : "")} onClick={() => setDims(!dims)} title="Dimensions">
              <IconRuler width={16} height={16} />
            </button>
            <button className={"toggle" + (seat ? " on" : "")} onClick={() => setSeat(!seat)} title="Matching seat height">
              <IconChair width={16} height={16} />
            </button>
            <button className="toggle" onClick={() => setResetKey((k) => k + 1)} title="Reset view">
              <IconReset width={16} height={16} />
            </button>
          </div>

          {failed && (
            <div className="stage-alert">
              <IconWarn />
              <div>
                <b>This combination can't be built from standard parts.</b>
                {result!.errors.map((e, i) => (
                  <p key={i}>{e}</p>
                ))}
                {result!.tiers.some((t) => t.ok) && (
                  <p>
                    Works in:{" "}
                    {result!.tiers
                      .filter((t) => t.ok)
                      .map((t) => (
                        <button key={t.id} className="link" onClick={() => update({ tier: t.id, species: {} })}>
                          {t.label} ({money(t.total, good?.purchase.currency)})
                        </button>
                      ))}
                  </p>
                )}
              </div>
            </div>
          )}

          {good && tab === "guide" && (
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

          {good && tab !== "guide" && (
            <div className="stage-summary">
              <span className="dot" style={{ background: MARK_COLOURS[mark?.colour ?? ""] ?? "#ccc" }} />
              <span>
                {good.dimensions.length_mm} × {good.dimensions.width_mm} × {good.dimensions.height_mm} mm
              </span>
              <span className="sep" />
              <span>{Array.from(new Set(Object.values(good.materials).map((m) => m.species_name))).join(" + ")}</span>
              <span className="sep" />
              <b>{money(total, good.purchase.currency)}</b>
              {busy && <span className="spinner" aria-label="Updating" />}
            </div>
          )}
          <div className="stage-hint">Drag to rotate · Scroll to zoom · Click a part</div>
        </div>

        <aside className="side">
          <nav className="tabs" role="tablist">
            {(
              [
                ["design", "Design"],
                ["materials", "Wood & price"],
                ["guide", "Build guide"],
              ] as [Tab, string][]
            ).map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>
                {label}
                {id === "materials" && total !== undefined && <span className="tab-badge">{Math.round(total)}</span>}
              </button>
            ))}
          </nav>
          <div className="side-scroll">
            {tab === "design" && (
              <DesignPanel catalog={catalog} option={option} values={values} result={result} update={update} setOption={setOption} />
            )}
            {tab === "materials" && (
              <MaterialsPanel
                catalog={catalog}
                option={option}
                result={result}
                good={failed ? null : good}
                spec={spec}
                update={update}
                onCsv={onCsv}
                onCopyCuts={onCopyCuts}
              />
            )}
            {tab === "guide" &&
              (good && !failed ? (
                <GuidePanel catalog={catalog} good={good} step={step} setStep={setStep} onPrint={printManual} printing={printing} />
              ) : (
                <div className="panel-body">
                  <p className="fine">Fix the design first: a guide is only written for designs that can be built.</p>
                </div>
              ))}
          </div>
        </aside>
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
              setSpec(d.spec);
              setName(d.name);
              setSavedId(null);
              setDrawer(false);
              setResetKey((k) => k + 1);
              flash(`Imported “${d.name || "design"}”. Press Save to keep it.`);
            } catch (e) {
              flash(String((e as Error).message));
            }
          }}
          onClose={() => setDrawer(false)}
        />
      )}
      {toast && <div className="toast">{toast}</div>}
      {printData && good && (
        <PrintManual catalog={catalog} good={good} name={name} cover={printData.cover} images={printData.images} />
      )}
    </div>
  );
}
