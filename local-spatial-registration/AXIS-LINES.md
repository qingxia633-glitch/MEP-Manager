# Native axis-line spatial registration v1

**Contract.** The existing resolver accepts an optional `witness_kind: native_axis_lines`. Select lines by handle in two reviewed native frames. Provide two intersecting control lines and disjoint check lines, with a one-to-one directed endpoint signature in the two local definitions. Specify the cell by four source handles in cyclic boundary order. The controls must be adjacent sides and the opposite two sides must be checked. Names never select a witness.

**Invariant.** An endpoint is a measurement of its parent LINE. Every intersection retains both parent identities and finite parameters. Only the corner formed by the two held-out sides can serve as a cell-corner check independent of both fit lines. Shared drawing geometry is not an independent survey or a release approval.

**Failure.** Reject missing or duplicate geometry, reused lines, mismatched direction, incomplete acquisition, unverified instance paths, parallel or coincident boundaries, infinite-line extensions, invalid cells and residuals beyond the supplied reviewed policy. Bound projections by both native cells and the reviewed window. A crossing segment exposes only its clipped interval.

**Acceptance.** Replay from file pins and the clean acquisition trace, verify fit and holdout endpoints separately, compare with the frozen wall registration, and reclassify complete native edges in both directions. Wall requests retain their existing entry point and result format. Only XY spatial query eligibility is extended.

### Request and result

Use the existing `resolve.py --input REQUEST --output NEW_FILE` command. Retain the project, two pinned native frames, reviewed frame IDs and precision policy of the wall request format. Bind each query to the relevant frame ID. The optional witness kind selects the additive contract `NativeAxisLineRegistrationVersion = 1`; `LocalCrossDisciplineRegistrationVersion` stays at 1.

Supply `selections.controls` (two pairs) and `selections.checks` (at least two other pairs) with only the native `source` and `target` handles. Supply `selections.cell` in cyclic order, e.g. west, south, east, north. The opposite corner must use two checked lines. Within each frame, a coincident duplicate segment in either direction blocks selection. Across frames the ordered local XYZ endpoints must correspond. Independently redrawn definitions with different local coordinates need a separate correspondence basis.

Optional `selections.source_label_refs` maps source line handles to reviewed TEXT handles in the same definition. The reader returns their native strings as lexical candidates. Repeated names remain ambiguous. Neither side selects lines by text.

Ordinary definition probes keep their existing pin format. For a hop supplied by a targeted axis batch, pin the report with `path` and `sha256`, its separate `trace` with the same two fields, the exact `shadow` path and the reviewed `snapshot_sha256` and `dwg_sha256`. A nested batch may supply multiple successive hops. The reader verifies a single static instance chain, native INSERT transforms, member counts, snapshot and Shadow identity, and the ordered zero-DBMOD trace. The reviewer supplies trusted source selections; a hash only verifies the selected bytes.

Each source/target witness pair retains both LINE identities, raw local endpoints, transformed endpoints, directed vectors and source probes. Corners are derived by intersecting two finite segments, with canonical parent order, native parameters and a stable ID bound to both parents and the frame. The fitted similarity uses both endpoints of each control line. Endpoint and corner residuals are checked in target units. The two checked sides validate one independent corner. The remaining mixed corners each share a fit line.

The query polygon is the intersection of the reviewed window, finite source cell and inverse-mapped finite target cell. Source and target polygons are given in both display and decimal coordinates. A top-level native endpoint keeps the existing reference format. A definition LINE endpoint uses `handle`, its full `parent_path`, and `line_end` set to `start` or `end`. A two-endpoint query is a straight chord. Its `qualified_parameter_interval` is relative to native query order; a tangent contact is `boundary_touch`. Recovery approvals remain upstream.

Original DXF decimal strings are preserved. Translation-only INSERT chains use decimal offsets and bases directly. For other supported transforms the existing geometry module supplies binary WCS, explicitly identified in the witness. The decimal matrix preserves native translations below the display coordinate resolution. Target axis labels, engineering applicability and quantity eligibility have separate status fields.
