# Residential Laying Applicability V0.1

## Contract

Run `python -B residential-quantity-workflow/laying_applicability.py --catalog file --sha256 PIN --identity file --output new.json` or call `query(path, pin, identity)`. A query selects one complete top-level ModelSpace route. It returns read-only evidence for design review. No budget, registry, graph, DWG, quantity or execution writes. The old workflows do not call this query.

Use an independently pinned version 1 catalog with scope (drawing, dwelling, floor), identity, native_sha256 (route_intervals.key_of), manifest and evidence. Use path and sha256 for each file reference, relative to its referring document. Optional purpose and slab references invoke the existing queries against the same manifest. An optional history reference supplies adverse findings and comparisons from the corresponding design view, never a positive authority. Keep the input extracts, their digests, the source drawings and any reviewed mappings under independent control. A self-consistent file does not authenticate its author or the completeness of a capture.

The version 1 evidence extract repeats scope, identity, native_sha256 and manifest_sha256. Its sheets identify the drawing, snapshot, frame, revision, building and project. Each has its own DWG reference and native TEXT records with object identity, owner, type, insertion and literal value. Addresses use [sheet ID, handle]. A sheet ID must resolve uniquely. Use explicit legend row pairs, system row groups (configuration, circuit, purpose, material), and groups of context addresses. The panel specification uses the existing row grammar. Context includes unstructured notes, detail references and alternative circuit observations. They stay visible even when their scope cannot be established.

A separate optional outgoing schedule extract binds one route, both observed endpoint instances, the unique named panel, full system row and exact project context. It records the native source, the selected line fingerprint and the applicable clause addresses. It is a typed upstream observation, never a caller-provided success flag. Every mapped clause carries its own range, exact source wording, applicable context and material. Only a small closed vocabulary of affirmative, negative, default and explicitly referenced clauses is interpreted. Other wording is unresolved. A composite specification is not a path partition. Preserve exclusions and require explicit evidence for any local override. No inference from nearest text, sheet order, color or a shared layer.

## Invariant

- Validate source hashes, unique JSON keys, drawing frame, normalized per-database handles, owners, instance path, floor and dwelling independently. Reuse PR #51 native declarations. Repeated references do not create entities. Different snapshots may reuse a handle.
- Report the observed linst group and its provenance separately from its interpretation. Missing, blank, duplicate, conflicting, malformed and unsupported inputs differ. CC, FC and WC require exact codes and matching project legend rows. A template value cannot replace an instance observation.
- A full candidate needs unambiguous interval coverage, an independently scoped applicable rule and a bound outgoing entry. Only witnessed intervals can be partial. Intervals use exact rational native segment parameters with segment i spanning [i,i+1]. A shared boundary contributes no additional segment. No shortest path, inferred connection or automatic FC substitution.
- Along-slab review requires independent compatible evidence for the upper slab and native CC. Preserve the ledger, construction and budget gates of slab_transition. Projected elevation events and purpose candidates cannot establish design scope. All grants remain null.

## Failure

Fail closed at both public entry points. Reject contradictory identity, source pins, ownership, frames, duplicate declarations, malformed locators or invalid ranges. Preserve unsupported, incomplete, competing and expressly excluded evidence separately. A missing observation is not a negative statement. No registry, execution, procurement or deployment authorization follows from any result.

## Acceptance

The public-query matrix in tests/test_laying_applicability.py uses synthetic positive and adversarial evidence and regenerates hashes after mutations. Exercise scope, identity, duplicate keys, material and system binding, denial, partial coverage, conflict, explicit overrides, unresolved combinations, references, geometry and permutation controls. Translation, rotation and identifier changes must not change supported semantics. No use of real handle constants as business logic. Replay real records separately, retain existing residential IDs, current contract, Pass4, Test 15 and frozen baselines. No actual height conversion or quantity issuance occurs here.

## Scope of this version

The selected line is a top-level LINE or open LWPOLYLINE. Containment checks use the rectangular dwelling locator. A curved edge stays unresolved without an interior coverage proof. A negative scope or geometry finding in a linked history can block but never grant a candidate. Endpoint coincidences and approximate name comparisons are inspection hints only. No opening, crossing or overlapping segment is healed.

Use member=null and rules=[] when the independently sourced outgoing assignment is absent. For a scoped candidate supply a member with scope, identity, native_sha256, source, row, panel, ordered ends, system, material, circuit and assignments. The source must address the exact configuration/circuit and purpose statement. Its assignments repeat source, quote, span, via and overrides from the outgoing map. The item under rules also needs scope, identity, native_sha256, system, material and circuit. A range is a pair of strings on the native path. Only this narrowly typed extract has positive authority in V0.1. The query checks agreement and interval consistency. It cannot prove a human transcription genuine or discover omitted text from DWG bytes.

The supported expressions are the exact Chinese forms in CLAUSE and the explicitly linked references in clauses(). Reference and override addresses must resolve within the same applicable set. Groups under context do not supply applicability. Unmapped possible instructions conservatively hold a selection. Keep unrelated project context separate from a reviewed application extract. Explicitly preserve unknown scopes. A CC/WC row alone assigns neither a ceiling nor a wall interval.

PR #50 purpose conflicts and PR #51 projection-only or unresolved laying remain independent holds. An unconfirmed purpose alone is not competing positive evidence. A clean along_slab observation with only the ledger incomplete may be flagged for ledger review. That flag has no accounting authority. Compare independently serialized text locations only within 1e-7 drawing mm after identity and quotation checks. This has no effect on contour contact or route measurement.

Query errors reject the request. A valid observation with missing evidence returns its missing and conflict lists. possible_intervals contains unconfirmed claims for inspection. Only intervals contains evaluated scope. A schedule match is still a design hypothesis. The grants map stays null in every field. Examples in the tests are synthetic.

## Screening unassigned notes

Both query and CLI screen every supplied sheet text, including unreferenced records.
Only the exact mapped clauses and linked references can assign scope. The screening
copy folds width and case and ignores separators in Chinese instructions. A method
mention, prohibition, restriction, substitution, exception or unresolved reference
can only withhold support (`unmapped_laying_text`). It cannot create a rule,
approve an alternative, or clear an existing conflict. Source quotes stay literal.

Exemptions use text addresses, not topic labels. The verified method legend pairs,
the descriptive CT bridge legend, exact template codes and the parsed methods suffix
of a system specification are structural fields. Other text, including the rest of
a specification, is still screened. Context topics, a sheet title or "fire only"
wording cannot prove independent system scope in v1. Keep such directions unresolved
until independently scoped evidence is available. Neutral titles and room names
do not by themselves impose a hold. Screening is conservative, not a complete
natural-language parser or a guarantee that all drawing text was captured.
