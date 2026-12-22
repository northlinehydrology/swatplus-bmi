# Draft issue for swat-model/swatplus: what `lu_change` resets and what it keeps

Draft for Andrew to read, edit and post himself. Not posted. Two questions, asked as questions: the answers decide
whether a study should treat each as SWAT+'s intent or as something to work around.

---

**Title:** `lu_change`: should the time of concentration and the urban settings follow the new land use?

**Version:** 62.0.1, `actions.f90` (`case ("lu_change")`), `plant_init.f90`, `time_conc_init.f90`.

A decision table's `lu_change` resets an HRU's land use, plant community, curve number (`cn2_init`) and composite USLE
factor ("reset composite usle value - in hydro_init"). Two things it doesn't reset:

1. **The time of concentration and surface lag.** `tconc(j)` and `brt(j)` are computed once at start-up in
   `time_conc_init.f90`, from the starting land use's overland Manning's n (`ovn`) and the HRU's area. `lu_change`
   sets the new land use's `ovn` (in `plant_init`) but doesn't call `time_conc_init`, so a forest HRU that is built on
   keeps the forest's slower surface lag, and MUSLE's peak rate (`ero_pkq.f90`) keeps the forest's `tconc`. Is that
   intended, or should `lu_change` recompute `tconc` and `brt` as it does `usle_mult`?

2. **The urban land use after a change to a non-urban one.** `plant_init` sets `hru(j)%luse%urb_lu` only when the new
   land use names an urban type (`if (lum(ilum)%urb_lu == urbdb(idb)%urbnm)`), so an HRU changed from urban to
   non-urban keeps its urban type and washoff. Should it be set back to 0 when the new land use has none?

Found while building dated land change for a coupled basin model (Dec 2026), confirmed by reading the source. The
model works around both for now: the time of concentration is kept as an assumption, and urban to non-urban changes are
refused.

Andrew Sommerlot
Northline Hydrology
