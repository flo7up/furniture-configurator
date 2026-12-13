import { useState } from "react";
import type { ProductInfo } from "../types";
import { ProductPictogram } from "./icons";

const cm = (mm: number) => Math.round(mm / 10);

/** The product's own picture (web/public/gallery, drawn by the 3D view); the pictogram where it is missing. */
function Picture({ product }: { product: string }) {
  const [missing, setMissing] = useState(false);
  if (missing) {
    return (
      <div className="gallery-glyph">
        <ProductPictogram product={product} />
      </div>
    );
  }
  return <img src={`/gallery/${product}.jpg`} alt="" loading="lazy" onError={() => setMissing(true)} />;
}

/**
 * What a new visit opens with instead of a piece nobody asked for: the kinds of furniture to start from.
 * A tap builds that piece at its usual size; describing a piece in the chat does the same in words.
 */
export function Gallery({
  products, chat, busy, onPick, keep, onKeep,
}: {
  products: ProductInfo[];
  /** The chat is set up here, so a piece can be described instead of picked. */
  chat: boolean;
  /** The design team is building from the person's words: its piece will take the gallery's place. */
  busy: boolean;
  onPick: (id: string) => void;
  /** A piece is designed already and another kind is being picked: its name, and the way back to it. */
  keep?: string;
  onKeep?: () => void;
}) {
  return (
    <div className="gallery">
      <div className="gallery-head">
        <h2>{busy ? "The design team is building your piece…" : keep ? "Pick another piece" : "Pick a piece to start from"}</h2>
        <p>
          {busy ? "It appears here in a moment."
            : keep ? "It starts at its usual size. Undo brings your piece back."
            : chat ? "Or describe yours in the chat. Everything can be changed afterwards." : "Everything can be changed afterwards."}
        </p>
        {keep && onKeep && !busy && (
          <button className="btn small" onClick={onKeep}>
            Keep my {keep}
          </button>
        )}
      </div>
      <div className="gallery-grid">
        {products.map((p) => (
          <button key={p.id} className="gallery-card" onClick={() => onPick(p.id)} disabled={busy}>
            <Picture product={p.id} />
            <span className="gallery-name">{p.name}</span>
            {p.start && (
              <span className="gallery-sub">
                {p.start.from_total !== null && <>from {p.start.currency} {Math.round(p.start.from_total)} · </>}
                {cm(p.start.length_mm)} × {cm(p.start.width_mm)} cm
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}
