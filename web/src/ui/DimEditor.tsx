import { useEffect, useRef, useState } from "react";

/** A size of the piece that can be changed where it is drawn: a number inside its range, or one of a few sizes. */
export type DimField =
  | { kind: "number"; title: string; value: number; min: number; max: number; step: number; apply: (v: number) => void }
  | { kind: "pick"; title: string; value: number | null; note: string;
      options: { value: number; label: string; sub: string }[]; apply: (v: number) => void };

/**
 * The small editor that opens on a tapped size label in the 3D view: type the size and press Enter. A value
 * outside the range is brought to its nearest end, so nothing typed here can make the piece unbuildable by range.
 */
export function DimEditor({
  field, x, y, onClose,
}: {
  field: DimField;
  /** Where the label stands, in the stage's own pixels. */
  x: number;
  y: number;
  onClose: () => void;
}) {
  const box = useRef<HTMLFormElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState(field.kind === "number" ? String(field.value) : "");
  useEffect(() => {
    input.current?.select();
    const away = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) onClose();
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [onClose]);

  const typed = Number(text);
  const valid = field.kind === "number" && text.trim() !== "" && Number.isFinite(typed);
  const fitted = field.kind === "number" && valid
    ? Math.min(field.max, Math.max(field.min, Math.round(typed / field.step) * field.step)) : null;
  return (
    <form
      ref={box}
      className="dim-editor"
      style={{ left: x, top: y }}
      onSubmit={(e) => {
        e.preventDefault();
        if (field.kind === "number" && fitted !== null) {
          if (fitted !== field.value) field.apply(fitted);
          onClose();
        }
      }}
    >
      <div className="dim-editor-title">{field.title}</div>
      {field.kind === "number" ? (
        <>
          <div className="dim-editor-row">
            <input
              ref={input}
              type="number"
              inputMode="numeric"
              value={text}
              min={field.min}
              max={field.max}
              step={field.step}
              aria-label={field.title}
              onChange={(e) => setText(e.target.value)}
            />
            <span>mm</span>
            <button type="submit" className="btn primary small" disabled={!valid}>
              Set
            </button>
          </div>
          <div className="dim-editor-note">
            {fitted !== null && fitted !== typed
              ? `Will be ${fitted} mm: it can be ${field.min} to ${field.max} mm.`
              : `${field.min} to ${field.max} mm`}
          </div>
        </>
      ) : (
        <>
          <div className="dim-editor-picks">
            {field.options.map((o) => (
              <button
                key={o.value}
                type="button"
                className={"dim-pick" + (o.value === field.value ? " active" : "")}
                onClick={() => {
                  if (o.value !== field.value) field.apply(o.value);
                  onClose();
                }}
              >
                <b>{o.label}</b>
                <span>{o.sub}</span>
              </button>
            ))}
          </div>
          <div className="dim-editor-note">{field.note}</div>
        </>
      )}
    </form>
  );
}
