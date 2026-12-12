"""Convert the pattern-library workbook into catalog YAML files (one per layer)."""
import re
import sys
from pathlib import Path

import openpyxl
import yaml

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

wb = openpyxl.load_workbook(SRC)


def key(h: str) -> str:
    k = re.sub(r"\(.*?\)", "", h).strip().lower()
    k = re.sub(r"[^a-z0-9]+", "_", k).strip("_")
    return k


def ids(v):
    if v is None:
        return []
    return [x.strip() for x in str(v).replace("+", ",").split(",") if re.match(r"^[A-Z]{2}-\d+$", x.strip())]


def rows(ws, header_row):
    headers = [key(c.value) for c in ws[header_row] if c.value]
    out = []
    for r in ws.iter_rows(min_row=header_row + 1, values_only=True):
        if r[0] is None:
            break
        out.append({h: v for h, v in zip(headers, r) if v not in (None, "")})
    return out


def dump(name, data, header):
    path = OUT / f"{name}.yaml"
    with path.open("w", encoding="utf-8") as f:
        f.write(f"# {header}\n# Source of truth for the configurator. Edit here, not in the Sheet.\n")
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, width=110)


structures = rows(wb["Structures"], 1)
for s in structures:
    s["stock_parts"] = ids(s.get("stock_parts"))
    s["connections"] = ids(s.get("connections"))
dump("structures", {"structures": structures}, "ST - structural patterns")

connections = rows(wb["Connections"], 1)
dump("connections", {"connections": connections}, "CN - connections (shop-bought hardware + simple drilling)")

parts = rows(wb["Stock parts"], 1)
for p in parts:
    p["used_in"] = ids(p.get("used_in"))
dump("stock_parts", {"stock_parts": parts}, "CP - stock parts available at a Baumarkt / online shop")

safety = rows(wb["Safety"], 1)
dump("safety_rules", {"safety_rules": safety}, "SF - child-safety rules")

marks = []
for r in wb["Ergonomics"].iter_rows(min_row=4, max_row=11, values_only=True):
    m = {"size_mark": r[0], "colour": r[1], "age_indication": r[2]}
    if r[3] is not None:
        m["seat_height_mm"] = r[3]
        m["table_height_mm"] = r[4]
    m["source"] = r[6]
    marks.append(m)
fr = []
for r in wb["Ergonomics"].iter_rows(min_row=15, max_row=18, values_only=True):
    fr.append({"id": r[0], "rule": r[1], "description": r[2]})
dump("ergonomics", {"size_marks": marks, "functional_rules": fr}, "EN 1729-1 size marks + functional rules")

repos = rows(wb["Repos"], 1)
dump("repos", {"repos": repos}, "RP - existing projects assessed for reuse")

pt = []
for r in wb["Play table v0"].iter_rows(min_row=4, max_row=7, values_only=True):
    pt.append({
        "id": r[0], "concept": r[1], "structures": ids(r[2]), "connections": ids(r[3]),
        "stock_parts_note": r[4], "stock_parts": ids(re.findall(r"CP-\d+", r[4] or "") and ", ".join(re.findall(r"CP-\d+", r[4]))),
        "size_mark": r[5], "tool_tier": r[8], "pros": r[9], "cons": r[10],
    })
dump("play_table_options", {"options": pt}, "PT - play table v0 composition options")
print("done")
