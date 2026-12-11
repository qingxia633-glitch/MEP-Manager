# Residential panel and system row field binding v0.1

## Contract

An optional floor and dwelling entry in the pinned parameter profile, `panel_row_sources[dwelling]`, selects a project-reviewed layout and its native sources. The normal residential CLI returns the additional `budget.panel_system_row` projection, without issuing quantities. Select the system through the dwelling's existing system profile. The profile supplies native addresses (configuration, circuit, purpose and material TEXT), not field values to publish. The drawing capture and locator may represent different sheets in one file or different snapshots. The system title block must identify the expected building, revision and drawing. This first version reads graphical horizontal outgoing rows in a reviewed window, with top-level TEXT and line geometry in WCS; other coordinate encodings require a separately supported capture. The existing dwelling inventory supplies native route and device identities and geometric witnesses.

## Invariants

A row key includes project, sheet, snapshot, space, instance path, owner, title frame, configuration TEXT and row label. Each field carries its native TEXT address, WCS and zero-based half-open character range. The raw designation and installation codes are preserved. Only an explicitly classified individual-conductor product can supply a conductor count. Section, cable cores and number of circuits are separate concepts. A local visible ATTRIB and its owning INSERT form one observation. The KeyOwnWireId backlink and the inventory extraction must agree on that observation. The system row and local count remain distinct even when both values agree.

The profile and independent project evidence are reviewed inputs to an **unissued** workflow. Their hashes verify bytes, not design release or engineering authority. The exact subject of a structured design cross-reference must match the panel or route instance, floor and dwelling and the selected row. Candidate configuration alone, identical text and device contact cannot establish membership. Scope-specific design evidence never assigns a physical terminal, as-built control or service circuit.

## Failure and acceptance

Reject mismatched scopes, frames, stale source bytes, incompatible native identities, or wrong row selections. Preserve missing observations, ambiguous counts, competitive fields and unverified conduit selection. A complete same-panel face, actual entering conductors and applicable contract can demonstrate the conditional arithmetic; formal reserve and procurement remain with the existing execution contracts. No interval or switch mark supplies a panel-entry conductor. Test the production CLI projection on the reviewed study. Use synthetic fixtures for independent same-definition instances, equal-text rows, visibility/backlinks, scope and version mismatches, and complete and incomplete reserve evidence. Keep the existing CLI output unchanged when no panel source is selected.


## Pinning and results

In the existing CLI select the dwelling and floor normally. An optional pin at
`parameters.floors[floor].panel_row_sources[dwelling]` enables the projection.
Pin the layout, both native captures, the original drawing byte sources and all
referenced evidence documents in the parameter profile's evidence_files. A
field reference has source (path and SHA-256) and path (dictionary keys and
zero-based list indices). A reviewed layout contains the workflow scope,
panel identity, system snapshot/sheet/space/instance path, visible view and
border references, graphical row window, graphic handle, row registry,
selection evidence and the complete observation-register reference. The registry
binds the selected panel and dwelling scope to the row key, four TEXT roles,
line graphic and window. The independent visible-border capture supplies its
instance identity and extent. Project reviewers prepare these inputs; providing
a new file digest does not authorize a release or settle a quantity.

Read the source register for scoped design indices, outgoing members, selected
same-panel face dimensions, a verified incoming-conductor list and the
applicable wire contract clause. Candidate/foreign records cannot complete a
basis. The contract code and wording must resolve to different columns of the
same source row. Optional panel identifier attributes and multiple competing
indices may prevent an instance match. Coordinate overlap and common device
outlines never provide a membership record.

The result separates source row tokens, a route's own native XDATA, visible
object-bound marks, per-field competition and the explicitly supported design
fields. A row supplies neither an actual circuit nor a local mark. A known
different wire product cannot inherit the row's conductor count or section.
The conditional reserve uses the existing residential half-perimeter arithmetic
when all operands and contract evidence are verified. Read its
conditional_single_wire_m only as a non-issued what-if. formal_single_wire_m,
procurement and actual ports stay null; the production admission/issuance
entry remains separate. Input review, actual drawing release, authorization
and registry completeness cannot be asserted through this output.

Run `python -B -m unittest discover -s residential-quantity-workflow/tests -p test_panel_system_row.py -v`
from the repository root. Public tests contain synthetic documents only; the
project evidence and actual source selections remain external.
