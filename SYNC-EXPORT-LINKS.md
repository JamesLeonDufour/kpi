# Synchronous export links in the Downloads UI (retired)

This branch used to add **Copy CSV / Copy XLSX sync link** buttons to each row
of *Project → Data → Downloads → Exports* (commits `038f6237d`, `aff33fb15`,
`5d3bfd83f`, September 2026).

**Retired on 2026-12-02** when the branch was synced with upstream. Upstream
KoboToolbox shipped the same feature (kobotoolbox/kpi#7782, #7832, #7861):
Downloads now has its own **Synchronous exports** table under the Exports
list, with *Copy CSV sync link* / *Copy XLSX sync link* actions and a link to
the support article. During the merge `ProjectExportsList.tsx` was taken from
upstream, and our helper `exportSettingsMatchUtils.ts` (and its tests) were
deleted because nothing used them any more.

## What changed for users

| | Our buttons (before) | Upstream table (now) |
|---|---|---|
| Where | On each export row, matched back to the export setting that produced it | A separate table listing saved export settings |
| Which exports | Any export that could be traced to a saved setting | Only settings that were **given a name** when exporting |
| Link | `…/export-settings/{setting}/data.csv` / `data.xlsx` | Same URLs |

If a user can't find their sync link: export again with **a name** filled in
(Downloads → advanced options → *Name export settings*), and it appears in the
Synchronous exports table. Existing links already pasted into Excel / Power BI
keep working, since the URL format did not change.

## Background worth keeping

A sync link belongs to an export **setting**, not to a finished export: it
regenerates the file from current data on every request. Deleting the
setting breaks the link; deleting a finished export does not. See the
[support article](https://support.kobotoolbox.org/synchronous_exports.html).
