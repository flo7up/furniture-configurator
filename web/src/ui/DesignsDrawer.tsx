import { useEffect, useRef } from "react";
import { money } from "../exporters";
import type { SavedDesign } from "../storage";
import { IconClose, IconDownload, IconDuplicate, IconPlus, IconTrash, IconUpload } from "./icons";

export function DesignsDrawer({
  designs, currentId, onOpen, onDuplicate, onDelete, onExport, onImport, onNew, onClose,
}: {
  designs: SavedDesign[];
  currentId: string | null;
  onOpen: (d: SavedDesign) => void;
  onDuplicate: (d: SavedDesign) => void;
  onDelete: (d: SavedDesign) => void;
  onExport: (d: SavedDesign) => void;
  onImport: (f: File) => void;
  /** Start over from the gallery of furniture; the saved designs stay. */
  onNew: () => void;
  onClose: () => void;
}) {
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="drawer-wrap" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="My designs">
        <header>
          <h2>My designs</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <IconClose />
          </button>
        </header>
        <p className="fine">
          Saved in this browser. Use a share link or a design file to move a design to another device.
        </p>
        <div className="drawer-actions">
          <button className="btn" onClick={onNew}>
            <IconPlus width={16} height={16} /> New design
          </button>
          <button className="btn" onClick={() => file.current?.click()}>
            <IconUpload width={16} height={16} /> Import design file
          </button>
          <input
            ref={file}
            type="file"
            accept="application/json,.json"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onImport(f);
              e.target.value = "";
            }}
          />
        </div>
        {designs.length === 0 ? (
          <div className="empty">
            No saved designs yet. Press <b>Save</b> (or Ctrl/⌘ + S) to keep the current one.
          </div>
        ) : (
          <ul className="saved">
            {designs.map((d) => (
              <li key={d.id} className={d.id === currentId ? "current" : ""}>
                <button className="saved-open" onClick={() => onOpen(d)}>
                  {d.thumb ? <img src={d.thumb} alt="" /> : <div className="thumb-empty" />}
                  <div className="saved-meta">
                    <b>{d.name || "Untitled design"}</b>
                    <span>{d.summary}</span>
                    <span className="muted">
                      {money(d.total, d.currency)} · {new Date(d.savedAt).toLocaleDateString()}
                    </span>
                  </div>
                </button>
                <div className="saved-tools">
                  <button className="icon-btn" title="Duplicate" onClick={() => onDuplicate(d)}>
                    <IconDuplicate width={16} height={16} />
                  </button>
                  <button className="icon-btn" title="Download design file" onClick={() => onExport(d)}>
                    <IconDownload width={16} height={16} />
                  </button>
                  <button className="icon-btn danger" title="Delete" onClick={() => onDelete(d)}>
                    <IconTrash width={16} height={16} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  );
}
