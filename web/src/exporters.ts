import type { GoodResult } from "./types";

const csvCell = (v: unknown) => {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

export function shoppingCsv(r: GoodResult, name: string): string {
  const p = r.purchase;
  const rows: unknown[][] = [
    [`${name || r.title}`, `${r.dimensions.length_mm} x ${r.dimensions.width_mm} x ${r.dimensions.height_mm} mm`],
    [`Shop: ${p.shop}`, `Prices ${p.currency} as listed on ${p.retrieved}; check in store`],
    [],
    ["Qty", "Item", "Shop article", `Unit price (${p.currency})`, `Total (${p.currency})`, "Used for", "Link"],
    ...p.lines.map((l) => [l.qty, l.name, l.sku ?? "", l.unit_price ?? "", l.total ?? "not priced", l.uses, l.url]),
    [],
    ["", "Total (priced items)", "", "", p.totals.total],
    [],
    ["Cut list for the cutting service"],
    ["Board / length", "Cut into"],
    ...p.pieces.map((pc) => [
      pc.name,
      pc.parts
        .map((id) => {
          const part = r.parts.find((x) => x.id === id)!;
          return part.role === "top"
            ? `${part.label} ${Math.round(part.length_mm)} x ${Math.round(part.width_mm)} mm`
            : `${part.label} ${Math.round(part.length_mm)} mm`;
        })
        .join("; "),
    ]),
  ];
  return "﻿" + rows.map((r) => r.map(csvCell).join(",")).join("\n");
}

export function money(v: number | null | undefined, currency = "CHF"): string {
  if (v === null || v === undefined) return "–";
  return `${currency} ${v.toFixed(2)}`;
}
