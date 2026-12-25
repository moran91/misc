# Drawing files

Everything here was drawn and calculated on a computer. Nothing has been built. A machine builder has to check the drawings before metal is cut.

| File | For whom |
|---|---|
| `machine-complete.step` | the whole machine in 3D, opens in any CAD program |
| `step/` | one file for each made part (148 kinds, 185 pieces) |
| `dxf/` | flat shapes of the parts that are laser cut without bending |
| `list-made-parts.csv` | metal shop: material, thickness, process, number of pieces |
| `cut-list-profiles.csv` | supplier of the aluminium slot profile |
| `list-bought-parts.csv` | bought parts and screws, with sizes |
| `list-cables.csv` | electrician: which cable leaves the control cabinet where. A proposal, the electrician decides |
| `pictures/` | views of the machine |

**Do not cut these before measuring the bought part:** cooker stand (cooker), bath shelf (water bath), pump tray (tomato pump head), forks at the counter (legs of
the counter), holes for the cable entries (inserts chosen by the electrician). The full list is in section 7 of `../docs/mechanical-concept.md`.

Bent parts: the shop decides bend radius and flat length for its own machines. The 3D file counts, not a flat shape.
