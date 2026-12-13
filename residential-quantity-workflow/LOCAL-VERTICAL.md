# Residential local vertical route evidence V0.1

The existing residential CLI accepts an optional, per-dwelling evidence selection in the floor parameter profile. Omit the selection to retain the ordinary workflow. The extension writes `budget.local_vertical` after native route discovery and the existing budget calculation.

## Input

1. In `floors[floor].local_vertical_sources[dwelling]`, list sheets with the existing file pin format `{path, sha256}`. Each sheet declares `version: 1`, the exact building, floor, dwelling and locator in `instance`, and the selected spatial source in `registration_sha256`.
2. Each sheet record names the native `route` and `device`, switch `end`, common vertical `datum`, source pointers to both identities, and its scenario choices. Identity includes project, drawing, snapshot, native space, owner, full instance path and handle. The inventory must identify one switch at the selected end of a switch-drop route.
3. The sheet references a separate project fact register by `fact_register: {sha256, key}`. Register this file and its underlying source documents in the existing profile’s `evidence_files`. The register’s `records[key]` binds `subject: {instance, route, device, end, datum}`, the registration digest, and a dictionary of named `facts`. A field reference contains the source SHA-256, a list of dictionary keys or array indices in `path`, and the exact JSON value in `expected`. The workflow re-reads the referenced fields. Project staff prepare the semantic register from applicable drawings. File hashes establish integrity; they grant no engineering approval.
4. Each fact declares its engineering `role`, panel or installation-side `scope`, `basis` (design, observation, derived, assumption or unresolved), `approval: research_only`, and evidence references. Numeric inputs use a string or integer, unit `mm` or `m`, and a common datum for absolute elevations. A thickness annotation can supply a literal prefix and suffix. A base elevation requires an explicit local offset, including zero. An already local elevation accepts no additional offset.
5. Each scenario selects one fact per slot with `{id, purpose, inputs}`. Purpose is `candidate` or `sensitivity`. A span marked `sensitivity_only` can only enter a sensitivity row. Competing support sides receive distinct spans. Total panel thickness and precast depth require separate roles and source fields. An installation side binds the finish, mounting height and entry. For a switch near a wet boundary, capture each plausible finish separately and retain its assumption. Missing side evidence gives an unresolved result.
6. A partial or ambiguous installation reference remains explicit. An actual pipe axis or entry elevation requires a typed source object with `kind`, exact `subject` and `scope`, `datum`, `unit` and `value`. An observed port offset additionally names its mounting reference. A precast embedment detail must affirm `embedded: true` for that subject and panel. Midplane and panel-bottom proxies always carry assumption status. A turn records segment, native parameter, direction, count, position basis, span and side. A located turn needs its own typed observation; an endpoint proxy is conditional. An endpoint’s graphical contact provides no physical inlet elevation.
7. Optional `measurement_references` provide addressable project contract clauses for inspection. They cannot generate a material item.

## Geometry and failure behavior

The selected panel defines slab top and bottom. For a midplane study, axis elevation equals top minus half the total thickness. For a bottom proxy, entry elevation equals local finished-floor elevation plus design panel-bottom height. The vertical distance is the absolute difference of the two elevations. A single downward transition at a covered native endpoint permits an unissued horizontal-plus-drop trial. A reversed height order, wrong direction, missing source or uncovered transition cannot provide a complete path. Invalid bindings reject the input. Missing observations preserve independently supported geometry.

For a composite assembly, the program also reports the precast interface and the derived topping thickness. An axis at or below the interface requires affirmative embedment evidence to admit a construction-compatible trial. Geometric trial results with insufficient assembly evidence retain their issues. Actual site routing and authorization require separate evidence.

## Output and contract accounting

The parent record retains the native identities, sources, observations and selected mappings. In each mutually exclusive row, `horizontal_m`, `distance_m`, `geometric_trial_path_m`, and `conditional_path_m` distinguish horizontal length, elevation difference, one-turn geometric trial, and a trial with compatible construction evidence. The output retains the native transition XY, axis and inlet basis, levels and unresolved reasons. `actual_path_m`, `formal_path_m`, material and procurement quantities stay null in this research workflow. No summation across scenarios is defined.

For the BX contract evidence, QD.004 includes the specified slab/wall vertical depth in the conduit price. QD.007 governs individual wire length and applicable panel reserve. QD.008 includes the box-to-luminaire connection. The profile records these clauses independently of geometric distance. Existing material rules and the production issue entry continue to control material quantities.

## Verification

Run `python -B -m unittest discover -s residential-quantity-workflow/tests -p test_local_vertical.py -v` from the repository root. The synthetic cases exercise independent elevations, scoped source bindings, conflicting support sides, missing evidence, direct inlets, proxies and precast embedment. The real project’s private acceptance inputs use the same CLI as any other dwelling.

## Explicit budget axis V0.1

**Contract.** A design-budget view may request one reviewed set by its lowercase SHA-256
in `budget_axes`. The installed `reviewed-budget-axes/<digest>.json` is independent of
query input. Its version 1 `design_budget_axes` record binds the manifest, exact scope,
body, window, regions and spatial project digests, a pinned vertical sheet and its
`sources` (paths relative to the registry or absolute). The source set includes the
independent fact register. Reuse the inventory, registration and local-level checks.
Do not modify the project manifest or replace any existing vertical record. Protect the
installation, dependencies, review directories and parent directories before deployment.
A digest proves file integrity. Reviewer identity and control of the installation remain
external deployment conditions.

**Invariants.** Each new sheet scenario uses its own `budget_axis` assumption. A typed
field in a separate pinned source binds the subject, registration, manifest, case,
selected fact keys, span, side, value, unit, datum, purpose, limitations and open items.
Use a panel-bottom proxy and one scoped ceiling-to-switch endpoint transition. Convert
absolute elevations to metres once. Compute V = axis − local finish − mounting height.
Use the full native H and directly marked n. Do not add a bend, bypass or second drop.

| Purpose | Scope | Result |
|---|---|---|
| `proxy` | reviewed length only | B, separately report n × (H + V) and unknown detours. No conditional full path, materials subtotal, contract quantity or coverage credit. |
| `sensitivity` | comparison only | C, geometry and separately labelled native-field sensitivity. No inferred switch count. |
| `candidate` | independently substantiated design route | A only for one compatible reviewed full-interval design, resolved construction, unique direct count and all existing gates. Revalidate every multi-drop member and the gap prior set. |
| Physical observations and issuance | existing contracts only | D stays separate. No new observations, construction results or authority. |

**Failure.** Reject unregistered, altered, mis-scoped or ambiguous evidence. Keep known
limitations and open engineering questions visible. A screen or proxy cannot change into
a complete design by supplying a different elevation. Alternatives never add together.
Ordinary midplane and physical observation semantics remain unchanged.

**Acceptance.** Exercise the real CLI with and without the opt-in, compare the prior JSON
and Markdown byte for byte and recalculate raw lengths independently. Use synthetic
direct-entry tests for changed evidence with recomputed pins, scope and instance
substitution, units, missing construction review, mutual exclusion, old combination
proofs, gap coexistence and a legitimate non-midplane complete case. No new switch count
rule or production quantity.

### Registration and selection

Add the review digest only to the existing `--design-budget` view. Keep the original
`scope`, `body` and `window` in the register and bind `regions_sha256` and
`spatial_project_sha256`. Use a `sheet` pin and the existing independent `fact_register`
format. For each scenario, select one axis fact with role `budget_axis`, basis
`assumption`, approval `research_only`, span scope, datum, unit and evidence.
Its first citation must resolve to a typed `budget_axis` object containing `subject`
(including end and datum), `manifest_sha256`, `registration_sha256`, the exact
`scenario`, `span`, `side`, `unit` (m or mm), `value` (decimal string or integer),
`limitations` and `open_items`. A proxy needs both nonempty lists. The `length_only`
span applicability is reserved for proxies. A sensitivity case cannot approve a count.

For reviewed axes, annotated numeric sources must match a whole signed decimal
with optional h= for thickness or 底边距地 for mounting height. Units m, mm, 米,
毫米 and ㎜ must agree with the register. Only a mounting height may include
安装 after a unit. Recorded affixes must match the parsed boundaries exactly.
Unsupported annotations require a separate numeric field.
The bottom proxy accepts only
`panel_bottom` or `not_physical_port` and any explicit reference must be
`panel_bottom`. Neither value represents a measured inlet.

A full candidate requires empty issue lists and a second citation in a different
source. Its `compatible_design_route` detail must repeat the entire `axis` object and
the selected `turn`, cover `interval` [0, 1], and identify the coordinated `clearance`
(section, clear status, min_axis_m and max_axis_m) and `transition` (node and
one_drop_no_detour path). These are reviewed design inputs. The calculation does
not infer structural feasibility. A combination with such a member binds the same
`budget_axes` digest on both the combination and its relevant witness, and the exact
selection sheet on that witness. Any previously reviewed pair must still match the
complete prior member set and updated drop proof.

For proxies read `vertical_alternatives[].proxy_wire_m` and the scoped
`axis_review` fields. The optional `summary.length_proxies` reports route and
scenario counts only. Run `python -B -m unittest discover -s residential-quantity-workflow/tests -p test_budget_axis.py -v`.
