# Panel outgoing and enclosure allowance v0.1

## Contract

Run the residential JSON design budget with an optional `--panel-outgoing request.json`.
The request selects one full native route identity and a review (null for observation).
The workflow first recomputes the original design view and panel field binding.
It adds an isolated panel_outgoing section only. The existing summary, history,
raw material alternatives, issued fields and the optional prior combinations stay intact.
There is no interface accepting a caller's subtotal, previously computed budget or dimensions.

## Invariants

* One plan database, ModelSpace owner, dwelling locator, type-label path, floor,
  panel and lamp, native straight path, system frame, configuration and outgoing row.
  A row text or touching a symbol never grants a service assignment. Handles are
  normalized within a snapshot. The system sheet may belong to another database.
* Require a separate, object-scoped independent review for the design index,
  conductor membership and service, actual type and installation case, surveyed
  effective entry, route stations, material scope and conductor schedule. No
  switch interpretation. A single reviewed upper entry on the enclosure top
  or lower entry on its bottom is supported. The horizontal endpoints must
  have explicit plan-reference approval. The height schedule goes from the lamp
  toward the panel, with all absolute changes counted once. Unknowns are not zero.
* Face from one selected panel outline. Use decimal metres or millimetres.
  The box bottom and effective entry have separate evidence. Ordinary and
  staggered installations require explicit selection. For a downward approach
  the drop is terminal reference minus finished level minus bottom minus entry
  offset. Reverse direction for a lower approach. Side, rear and extra bends
  require another version. No actual terminal, construction or procurement grant.
* Keep wire route, conduit design length, contract pipe basis and wire allowance
  separate. Count participating physical conductors at this panel end once
  under the applicable installation attachment. An exhaustive participant
  schedule is required even if it selects only part of the branch. Interference
  with route, service or count prevents independent wire qualification.
* Combine only after validating the exact prior view, complete member identities,
  all prior drop and recovery evidence and absence of any previous charge. Never
  add a horizontal partial to a full route. One new panel member per scenario.

## Failure

No review produces observations and explicit gaps. Missing evidence withholds
the affected components and any dependent total. Reject foreign or malformed
records, changed sources, ambiguous panels or terminals, contrary design scope,
repeated events or obsolete combination evidence. No change to the original view
when the option is absent. A missing review never affects replay without the option.

## Acceptance

Test public request validation and full interface replay. Include independent
synthetic positive examples, conflicting same-name and mirrored sources,
geometry, upper/lower entry, levels and reversals, material competition, contract
version, unit and face errors, participant subsets, aliases, duplicate claims and
withdrawal. Compare real project observations with independently recomputed
horizontal geometry. Keep unsupported engineering decisions pending.

## Input boundary

The request has exactly version (integer 1), route (the complete identity)
and review. Use null to obtain subject, prior and missing roles. No implicit
lookup on a request without a digest. The review pins the raw bytes of the
subject-keyed file under reviewed-panel-outgoing. This is a separate offline
installation, outside the user's write authority. Source files in the same
directory use their full SHA-256 plus .json. Every role carries the same subject,
a source document digest and a locator. An independent reviewer is responsible
for authenticating those document extracts and the physical choices. V1 cannot
infer them from a drawing or authenticate an arbitrary installation.

The prior key binds the freshly computed view, electrical records and profile
observations in that order. Independently reviewed panel index and full service
roles are mandatory for a route. Check any existing registered index, terminal,
membership and material evidence as well. Earlier scoped enclosure or entry
claims must be reconciled separately. Do not mix vertical datums.
This first version handles one unbranched, unmarked single-phase lighting
feeder with distinct L, N and PE roles or a subset. It requires an upright
dwelling label chain (the last symbol can be scaled or mirrored), straight
plan geometry and one unambiguous panel end. For each pipe alternative in the
view the reviewer pins code, size, methods and the same wire_basis key over
[service, installation, entry, stations, direction, finish, native horizontal].
Incompatible physical routes cannot be declared invariant. Conduit design
length additionally needs agreement on a recognized type and the selected
vertical and horizontal methods. The allowance needs matching independently
applicable and scoped affirmative installation provisions and a complete
participation schedule. Other wording, other purposes or unresolved changes
stay out. The optional result never replaces the baseline summary.

### Existing terminal evidence

A physical termination is optional for a design scenario. If a schedule exists
for the selected outlet, check every declaration even without a termination.
Also check installed lamp terminals. Only the complete role lighting, 照明 or
普通照明 is supported (NFKC, case fold, outer whitespace removed). A reserved,
incompatible, unknown or compound declaration cannot be overruled by the
service approval. Ambiguous terminal spelling or extra role fields require
reconciliation. Distinct devices and other ports confer no permission here.

### Outlet vocabulary

Require a device-scoped design port ID even without a physical schedule.
Accept positive numbers, lettered terminals, numbered equipment and circuit
port codes, and numbered Chinese 出线 or 端子 names. Match ASCII case and
full-width forms for collisions. Never discard spaces or invisible marks.
An indexed circuit alone cannot establish a service, a function or an actual
installation. Exact independent service and participation records are still
required. A selected port has at most one declaration per device. Unrecognised
designations need explicit review. SIM letter ports remain usable in fixtures.

## Isolated design outlet v2

For design-only evaluation, pass integer version 2, the same route identity and
the SHA-256 of the subject-specific design review. A null review leaves the
observations separate. Never carry a v1 port, a spare feeder or a different
dwelling's decision into this mode. There is no physical port assertion.

The design review and the separately installed basis bind the actual native
source and decision bytes, panel configuration, plan arrow, outlet scope,
design method, cell references and permitted participating cores. The review
also covers the original view, panel evidence and prior combination. The trusted
reviewer must authenticate extraction completeness and applicability independently.
Changing the request or recomputing a digest is insufficient. Keep the installed
basis, source bytes, program, dependencies, reviews and their parent directories
outside the query principal's write and replacement authority.

The first supported case is an ordinary single-phase lighting feeder on one
plan line. The wall-top interpretation requires reviewed geometry, ordinary
finished floor, upper slab and frame alignment. A different physical opening,
an offset or a conflicting path requires separate proof. Use the design axis
only once. The reference enclosure width plus height is applied independently
to each participating wire. Depth, physical slack and procurement are excluded.
Per-core schedules support BV with explicit section and prior end claims.
Unresolved competing pipes retain independent observations and no pipe amount.
A complete result is in panel_outgoing only. The original summary and partial
panel observation remain recoverable without changing any historical row.
Never add the native horizontal observation to its replacement or sum both views.
