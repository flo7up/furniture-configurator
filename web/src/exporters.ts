import type { GoodResult } from "./types";

const csvCell = (v: unknown) => {
  const s = v === null || v === undefined ? "" : String(v);
  return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

/** What each bought piece is cut into, in the order the cutting service works. */
export function cutRows(r: GoodResult): { piece: string; cuts: string[] }[] {
  const part = (id: string) => r.parts.find((x) => x.id === id)!;
  return r.purchase.pieces.map((pc) => ({
    piece: pc.name,
    cuts: pc.strips.length
      ? pc.strips.map(
          (s, i) =>
            `Strip ${i + 1}, ${Math.round(s.length_mm)} mm off the length: ` +
            s.parts.map((x) => `${x.label} ${Math.round(x.l)} x ${Math.round(x.w)} mm`).join(", "),
        )
      : pc.parts.map((id) => `${part(id).label} ${Math.round(part(id).length_mm)} mm`),
  }));
}

export function cutListText(r: GoodResult): string {
  return cutRows(r)
    .map((row) => `${row.piece}:\n${row.cuts.map((c) => `  ${c}`).join("\n")}`)
    .join("\n\n");
}

export function shoppingCsv(r: GoodResult, name: string): string {
  const p = r.purchase;
  const multi = p.shops.length > 1;
  const rows: unknown[][] = [
    [`${name || r.title}`, `${r.dimensions.length_mm} x ${r.dimensions.width_mm} x ${r.dimensions.height_mm} mm`],
    [`Shop: ${p.shops.join(" + ") || p.shop}`, `Prices ${p.currency} as listed on ${p.retrieved}; check in store`],
    [],
    ["Qty", "Item", "Shop", "Shop article", `Unit price (${p.currency})`, `Total (${p.currency})`, "Used for", "Link"],
    ...p.lines.map((l) => [l.qty, l.name, l.shop, l.sku ?? "", l.unit_price ?? "", l.total ?? "not priced", l.uses, l.url]),
    [],
    ...(multi ? Object.entries(p.by_shop).map(([shop, t]) => ["", `Subtotal ${shop}`, "", "", "", t]) : []),
    ["", "Total (priced items)", "", "", "", p.totals.total],
    [],
    ["Cut list for the cutting service"],
    ["Board / length", "Cut into"],
    ...cutRows(r).map((row) => [row.piece, row.cuts.join("; ")]),
  ];
  return "\uFEFF" + rows.map((row) => row.map(csvCell).join(",")).join("\n");
}

export function money(v: number | null | undefined, currency = "CHF"): string {
  if (v === null || v === undefined) return "–";
  return `${currency} ${v.toFixed(2)}`;
}
