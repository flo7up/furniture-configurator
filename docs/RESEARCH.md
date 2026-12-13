# Research

Research Sheet (pattern library with sources): [`docs/research/pattern-library-2026-12-12.xlsx`](research/pattern-library-2026-12-12.xlsx), written by `scripts/build_research_sheet.py`.

The catalog in `catalog/` was generated from that Sheet on 2026-12-12 with `scripts/import_sheet.py`. From now on, edit the YAML; regenerate from the Sheet only on purpose. The import does not know the fields added since (`design` blocks, connection `hardware` and `params`, `solid_wood`, `materials.yaml`, `shops/`), so a regeneration would drop them.

## Sources used

Ergonomics
- SATRA, EN 1729 size marks and colours: https://satra.com/spotlight/article.php?id=500
- Officeboffins, EN 1729 seat and table heights per size mark: https://www.officeboffins.co.uk/info/information/table-chair-height-guide/
- CATAS, EN 1729-1 overview (size marks set by popliteal height and stature): https://catas.com/uploads/media/catas-chairs-tables-school-eng.pdf

Safety
- CATAS, furniture safety requirements (CEN/TR 17202 summary: holes, gaps, accessible zones): https://catas.com/uploads/media/catas-safety-requirements-furniture-eng.pdf
- BSI, EN 17191 children's seating scope: https://knowledge.bsigroup.com/products/children-s-furniture-seating-for-children-safety-requirements-and-test-methods
- BSI, CEN/TR 17202 scope: https://knowledge.bsigroup.com/products/furniture-general-safety-guidelines-entrapment-of-fingers/standard

Stock parts
- Hornbach Leimholz listings: https://www.hornbach.de/s/leimholzplatte%20fichte%2018%20mm
- ZEG birch Multiplex thicknesses: https://zeg-holz.de/pdfexport/product/6d8d75f166b2e1d955fa539e4c5dc65b
- Hornbach Kantholz listings: https://www.hornbach.at/s/Kantholz
- Bauhaus cut-to-size service: https://www.bauhaus.info/kantholz/c/10004727
- OBI / Hornbach Hettich fittings: https://www.obi.de/p/8843971/verbindungsbeschlag-rastex-12-15-15-mm-x-20-mm-stahl-8-stueck

Repos: see `catalog/repos.yaml`.

## Not verified yet

- EN 1729-1 heights for size mark 0.
- Licences of rectpack, COMPAS Timber, O-LAP.
- Drilling specs marked "Typical practice" in `connections.yaml`.
