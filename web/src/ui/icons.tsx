import type { SVGProps } from "react";

const base = (p: SVGProps<SVGSVGElement>) => ({
  width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
  strokeWidth: 1.7, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, ...p,
});

export const IconImage = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="3.5" y="4.5" width="17" height="15" rx="2.5" /><circle cx="9" cy="10" r="1.6" /><path d="M20.5 15.5l-5-5-8.5 9" /></svg>
);
export const IconSave = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M5 4h11l3 3v13H5z" /><path d="M8 4v5h8V4" /><path d="M8 20v-6h8v6" /></svg>
);
export const IconShare = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" /><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" /></svg>
);
export const IconFolder = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M3 6h6l2 2h10v11H3z" /></svg>
);
export const IconExplode = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M4 4l5 5M20 4l-5 5M4 20l5-5M20 20l-5-5" /><rect x="10" y="10" width="4" height="4" /></svg>
);
export const IconCube = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" /><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" /></svg>
);
export const IconRuler = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="3" y="8" width="18" height="8" rx="1" /><path d="M7 8v3M11 8v4M15 8v3M19 8v4" /></svg>
);
export const IconEye = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z" /><circle cx="12" cy="12" r="2.8" /></svg>
);
/** A plan: a sheet with a size line and a figure beside it. */
export const IconPlan = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M3.5 19.5h11M3.5 17.5v4M14.5 17.5v4" /><rect x="3.5" y="5" width="11" height="9" rx="1" /><circle cx="19" cy="7" r="1.6" /><path d="M19 9.5v5.5M17 21l2-6 2 6M17 12h4" /></svg>
);
/** Holes: a board seen from the front with two bored holes. */
export const IconHoles = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="3" y="6" width="18" height="12" rx="1.5" /><circle cx="8.5" cy="12" r="2" /><circle cx="15.5" cy="12" r="2" /></svg>
);
export const IconChair = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M6 11h12M7 11v9M17 11v9M7 15h10" /></svg>
);
export const IconDrawer = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="3" y="5" width="18" height="6" rx="1" /><path d="M5 11v8h14v-8" /><path d="M10 15h4" /></svg>
);
export const IconPlay = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M8 5.5v13l10.5-6.5z" /></svg>
);
export const IconPause = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M9 5.5v13M15 5.5v13" /></svg>
);
export const IconReset = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M4 12a8 8 0 1 0 2.3-5.6" /><path d="M4 4v4h4" /></svg>
);
export const IconPrint = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M7 9V3h10v6" /><rect x="3" y="9" width="18" height="8" rx="1.5" /><path d="M7 14h10v7H7z" /></svg>
);
export const IconDownload = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 4v11M7 10l5 5 5-5M4 20h16" /></svg>
);
export const IconUpload = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 20V9M7 14l5-5 5 5M4 4h16" /></svg>
);
export const IconCopy = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V4H4v12h4" /></svg>
);
export const IconTrash = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" /></svg>
);
/** A room's corner: two walls and the floor, with a window. */
export const IconRoom = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 3v12M4 7l8-4 8 4M4 7v12l8-4 8 4V7" /><path d="M6.5 10.2l3-1.5v3.2l-3 1.5z" /></svg>
);
export const IconCheck = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M5 12l5 5L20 7" /></svg>
);
export const IconClose = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M6 6l12 12M18 6L6 18" /></svg>
);
export const IconArrow = ({ dir = "right", ...p }: SVGProps<SVGSVGElement> & { dir?: "left" | "right" }) => (
  <svg {...base(p)}>{dir === "right" ? <path d="M9 5l7 7-7 7" /> : <path d="M15 5l-7 7 7 7" />}</svg>
);
export const IconTree = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 3l6 8h-3l4 6H5l4-6H6z" /><path d="M12 17v4" /></svg>
);
export const IconWarn = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 4l9 16H3z" /><path d="M12 10v4M12 17v.5" /></svg>
);
export const IconDuplicate = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M14 11v6M11 14h6" /><path d="M16 8V4H4v12h4" /></svg>
);

export const IconShield = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z" /><path d="M9 12l2 2 4-4" /></svg>
);
export const IconInfo = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5M12 8v.5" /></svg>
);
export const IconCross = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><circle cx="12" cy="12" r="8.5" /><path d="M9 9l6 6M15 9l-6 6" /></svg>
);
export const IconCamera = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M4 8h3l2-2.5h6L17 8h3v11H4z" /><circle cx="12" cy="13" r="3.5" /></svg>
);

const WOOD = "#c99a63";
const WOOD_2 = "#b8854f";
const WOOD_3 = "#a8743f";
const STEEL = "#9aa0a6";

/** Pictogram of a design option, drawn from its structure and product. */
export function StructurePictogram({ structure, product, fronts, lid, id, low: lowProp }: {
  structure: string; product?: string; fronts?: boolean; lid?: string | null; id?: string; low?: boolean;
}) {
  const low = lowProp ?? product === "bench";
  const top = low ? 18 : 8;
  if (product === "cabinet") return <CabinetPictogram id={id ?? "CB-A"} />;
  if (product === "bed") return <ProductPictogram product="bed" />;
  if (structure === "ST-17") return <WallPictogram box={id === "WS-B"} />;
  if (structure === "ST-04" && low) {
    // storage bench: a box under the seat lid; the hinged lid is drawn a little open
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="8" y="19" width="48" height="18" rx="1.2" fill={WOOD_3} />
        <rect x="10.5" y="21" width="43" height="14" rx="0.8" fill={WOOD_2} />
        <rect x="27" y="22.5" width="10" height="2.4" rx="1.2" fill={WOOD_3} />
        {lid === "hinged" ? (
          <g transform="rotate(-14 56 18)">
            <rect x="6" y="15.5" width="52" height="3.2" rx="1.2" fill={WOOD} />
          </g>
        ) : (
          <rect x="6" y="15.5" width="52" height="3.5" rx="1.2" fill={WOOD} />
        )}
      </svg>
    );
  }
  if (structure === "ST-04") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="18" y="2" width="4" height="36" rx="1" fill={WOOD_3} />
        <rect x="42" y="2" width="4" height="36" rx="1" fill={WOOD_3} />
        {[2, 12, 22, 31].map((y) => (
          <rect key={y} x="22" y={y} width="20" height="3" rx="0.8" fill={y === 2 || y === 31 ? WOOD_2 : WOOD} />
        ))}
        {fronts && (
          <>
            {/* two doors in the middle, a drawer at the bottom */}
            <rect x="22.6" y="15.6" width="9.2" height="5.8" rx="0.6" fill={WOOD_2} />
            <rect x="32.2" y="15.6" width="9.2" height="5.8" rx="0.6" fill={WOOD_2} />
            <rect x="22.6" y="25.6" width="18.8" height="4.8" rx="0.6" fill={WOOD_2} />
            <circle cx="30.4" cy="18.5" r="0.7" fill={WOOD_3} />
            <circle cx="33.6" cy="18.5" r="0.7" fill={WOOD_3} />
            <circle cx="32" cy="28" r="0.7" fill={WOOD_3} />
          </>
        )}
      </svg>
    );
  }
  if (structure === "ST-03") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="4" y={top} width="56" height="5" rx="1.5" fill={WOOD} />
        <rect x="11" y={top + 5} width="6" height={37 - top - 5} rx="1" fill={WOOD_3} />
        <rect x="47" y={top + 5} width="6" height={37 - top - 5} rx="1" fill={WOOD_3} />
        <rect x="17" y={top + 5} width="30" height={low ? 4 : 7} rx="0.8" fill={WOOD_2} opacity="0.85" />
      </svg>
    );
  }
  const frame = structure === "ST-01";
  return (
    <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
      <rect x="4" y={top} width="56" height="5" rx="1.5" fill={WOOD} />
      {frame && <rect x="10" y={top + 5} width="44" height="5" rx="1" fill={WOOD_2} />}
      <rect x={frame ? 7 : 11} y={top + 5} width={frame ? 6 : 4} height={37 - top - 5} rx="1.2" fill={WOOD_3} />
      <rect x={frame ? 51 : 49} y={top + 5} width={frame ? 6 : 4} height={37 - top - 5} rx="1.2" fill={WOOD_3} />
      {!frame && <rect x="9" y={top + 5} width="8" height="1.6" fill={STEEL} />}
      {!frame && <rect x="47" y={top + 5} width="8" height="1.6" fill={STEEL} />}
    </svg>
  );
}

/** The four cabinet pieces: sideboard, dresser, nightstand, wardrobe. */
function CabinetPictogram({ id }: { id: string }) {
  const knob = (x: number, y: number) => <circle cx={x} cy={y} r="0.8" fill={WOOD_3} />;
  if (id === "CB-D") {
    // wardrobe: tall, two doors
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="20" y="2" width="24" height="34" rx="1" fill={WOOD_3} />
        <rect x="21.2" y="3.2" width="10.4" height="30.6" rx="0.6" fill={WOOD} />
        <rect x="32.4" y="3.2" width="10.4" height="30.6" rx="0.6" fill={WOOD} />
        {knob(30, 19)}{knob(34, 19)}
        <rect x="22" y="36" width="20" height="2" fill={WOOD_2} />
      </svg>
    );
  }
  if (id === "CB-B") {
    // dresser: a stack of drawers
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="16" y="6" width="32" height="30" rx="1" fill={WOOD_3} />
        {[7.4, 14.6, 21.8, 29].map((y) => (
          <g key={y}>
            <rect x="17.4" y={y} width="29.2" height="6" rx="0.6" fill={WOOD} />
            {knob(32, y + 3)}
          </g>
        ))}
        <rect x="18" y="36" width="28" height="2" fill={WOOD_2} />
      </svg>
    );
  }
  if (id === "CB-C") {
    // nightstand: small, a drawer over an open compartment
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="22" y="14" width="20" height="22" rx="1" fill={WOOD_3} />
        <rect x="23.2" y="15.2" width="17.6" height="7" rx="0.6" fill={WOOD} />
        {knob(32, 18.7)}
        <rect x="23.2" y="23.6" width="17.6" height="11" rx="0.4" fill={WOOD_2} opacity="0.55" />
        <rect x="23.5" y="36" width="17" height="2" fill={WOOD_2} />
      </svg>
    );
  }
  // sideboard: low and wide, doors in three columns
  return (
    <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
      <rect x="5" y="14" width="54" height="20" rx="1" fill={WOOD_3} />
      {[6.2, 23.8, 41.4].map((x) => (
        <g key={x}>
          <rect x={x} y="15.2" width="7.9" height="17.6" rx="0.5" fill={WOOD} />
          <rect x={x + 8.5} y="15.2" width="7.9" height="17.6" rx="0.5" fill={WOOD} />
          {knob(x + 6.6, 24)}{knob(x + 9.8, 24)}
        </g>
      ))}
      <rect x="7" y="34" width="50" height="2.5" fill={WOOD_2} />
    </svg>
  );
}

/** Kept for older imports. */
export const TablePictogram = StructurePictogram;

/** Pictogram of a product for the product picker. */
/** A wall shelf: boards on brackets, or an open box on the wall; the wall drawn behind, no floor contact. */
function WallPictogram({ box }: { box: boolean }) {
  return (
    <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
      <rect x="2" y="2" width="60" height="36" rx="2" fill="#efece6" />
      <path d="M2 37.5h60" stroke="#d9d3c8" strokeWidth="1" />
      {box ? (
        <g>
          <rect x="16" y="6" width="32" height="22" rx="1.2" fill={WOOD_3} />
          <rect x="18.5" y="8" width="27" height="8" rx="0.6" fill={WOOD_2} />
          <rect x="18.5" y="18" width="27" height="8" rx="0.6" fill={WOOD_2} />
        </g>
      ) : (
        <g>
          {[8, 18, 28].map((y) => (
            <g key={y}>
              <rect x="12" y={y} width="40" height="3.2" rx="1.2" fill={WOOD} />
              <path d={`M18 ${y + 3.2}v4h3M46 ${y + 3.2}v4h-3`} stroke={STEEL} strokeWidth="1.2" fill="none" />
            </g>
          ))}
        </g>
      )}
    </svg>
  );
}

export function ProductPictogram({ product }: { product: string }) {
  if (product === "shelf") return <StructurePictogram structure="ST-04" />;
  if (product === "wall-shelf") return <WallPictogram box={false} />;
  if (product === "cabinet") return <CabinetPictogram id="CB-A" />;
  if (product === "table") {
    // a dining table with a round top hint: wide top, four slim legs
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="6" y="10" width="52" height="4.5" rx="2.2" fill={WOOD} />
        <rect x="11" y="14.5" width="4" height="22.5" rx="1" fill={WOOD_3} />
        <rect x="49" y="14.5" width="4" height="22.5" rx="1" fill={WOOD_3} />
        <rect x="15" y="14.5" width="34" height="3.4" rx="0.8" fill={WOOD_2} />
      </svg>
    );
  }
  if (product === "stool") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="21" y="16" width="22" height="4.5" rx="2" fill={WOOD} />
        <rect x="23.5" y="20.5" width="3.6" height="16.5" rx="1" fill={WOOD_3} />
        <rect x="36.9" y="20.5" width="3.6" height="16.5" rx="1" fill={WOOD_3} />
        <rect x="27.1" y="20.5" width="9.8" height="3" rx="0.8" fill={WOOD_2} />
      </svg>
    );
  }
  if (product === "bed") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="5" y="8" width="4.5" height="29" rx="1" fill={WOOD_3} />
        <rect x="55" y="20" width="4" height="17" rx="1" fill={WOOD_3} />
        <rect x="9.5" y="10" width="2.5" height="12" rx="0.8" fill={WOOD} />
        <rect x="9.5" y="19" width="45.5" height="5" rx="2.2" fill="#e9e4da" />
        <rect x="9.5" y="24" width="45.5" height="5.5" rx="0.8" fill={WOOD} />
      </svg>
    );
  }
  if (product === "bench") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="6" y="20" width="52" height="5" rx="1.5" fill={WOOD} />
        <rect x="10" y="25" width="5" height="12" rx="1" fill={WOOD_3} />
        <rect x="49" y="25" width="5" height="12" rx="1" fill={WOOD_3} />
        <rect x="15" y="25" width="34" height="3" rx="0.8" fill={WOOD_2} />
      </svg>
    );
  }
  if (product === "desk") {
    return (
      <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
        <rect x="2" y="5" width="60" height="4.5" rx="1.5" fill={WOOD} />
        <rect x="5" y="9.5" width="4.5" height="28" rx="1" fill={WOOD_3} />
        <rect x="54.5" y="9.5" width="4.5" height="28" rx="1" fill={WOOD_3} />
        <rect x="9.5" y="9.5" width="45" height="4" rx="0.8" fill={WOOD_2} />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 64 40" width="64" height="40" aria-hidden>
      <rect x="4" y="12" width="44" height="4.5" rx="1.5" fill={WOOD} />
      <rect x="7" y="16.5" width="4" height="20.5" rx="1" fill={WOOD_3} />
      <rect x="41" y="16.5" width="4" height="20.5" rx="1" fill={WOOD_3} />
      <rect x="49" y="24" width="12" height="3" rx="1" fill={WOOD} />
      <rect x="50" y="27" width="2.5" height="10" rx="0.8" fill={WOOD_3} />
      <rect x="57.5" y="27" width="2.5" height="10" rx="0.8" fill={WOOD_3} />
    </svg>
  );
}
export const IconThumbUp = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M7 11v9H4v-9z" /><path d="M7 11l4-7a2 2 0 0 1 2.6 2.4L12.5 10H18a2 2 0 0 1 2 2.3l-1.2 6A2 2 0 0 1 16.8 20H7" /></svg>
);
export const IconThumbDown = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M7 13V4H4v9z" /><path d="M7 13l4 7a2 2 0 0 0 2.6-2.4L12.5 14H18a2 2 0 0 0 2-2.3l-1.2-6A2 2 0 0 0 16.8 4H7" /></svg>
);
export const IconChart = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M4 4v16h16" /><path d="M7 15l4-4 3 3 5-6" /></svg>
);
export const IconBack = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M15 6l-6 6 6 6" /></svg>
);

const FINISH: Record<string, string> = { wood: "#b98a5a", black: "#2b2b2b", leather: "#b8895a", steel: "#9da2a8" };

/** A small drawing of a handle from its catalog shape: knob, bar, leather pull or finger hole. */
export function HandleGlyph({ shape, finish }: { shape: string; finish: string }) {
  const c = FINISH[finish] ?? FINISH.wood;
  return (
    <svg className="handle-glyph" viewBox="0 0 28 16" width="28" height="16" aria-hidden>
      {shape === "knob" && <circle cx="14" cy="8" r="5" fill={c} />}
      {shape === "bar" && (
        <g stroke={c} strokeLinecap="round" fill="none">
          <path d="M4 8h20" strokeWidth="3" />
          <path d="M7 8v5M21 8v5" strokeWidth="2" />
        </g>
      )}
      {shape === "pull" && <path d="M5 11c3-8 15-8 18 0" stroke={c} strokeWidth="3.4" strokeLinecap="round" fill="none" />}
      {shape === "hole" && <circle cx="14" cy="8" r="5" fill="none" stroke="#8b7f72" strokeWidth="2" />}
    </svg>
  );
}
export const IconUndo = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M8 5L4 9l4 4" /><path d="M4 9h10a6 6 0 0 1 0 12h-3" /></svg>
);
export const IconRedo = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M16 5l4 4-4 4" /><path d="M20 9H10a6 6 0 0 0 0 12h3" /></svg>
);
export const IconNote = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M5 5h14v10H10l-5 4z" /><path d="M9 9h6M9 12h4" /></svg>
);
export const IconPlus = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><path d="M12 5v14M5 12h14" /></svg>
);
export const IconMore = (p: SVGProps<SVGSVGElement>) => (
  <svg {...base(p)}><circle cx="5.5" cy="12" r="1.3" /><circle cx="12" cy="12" r="1.3" /><circle cx="18.5" cy="12" r="1.3" /></svg>
);
