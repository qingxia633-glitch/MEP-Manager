# Local cross-discipline spatial registration v1

**Contract.** Verify a directed, orientation-preserving XY similarity between two specified ModelSpace instance paths. Input is a reviewed project request with pinned native reports, definition probes, DWGs, one-to-one vertex selections and a scale/residual policy. Output is local drawing-coordinate correspondence for spatial queries. Floor, Sheet, design release and engineering applicability retain their own unresolved status.

**Invariant.** Resolve each path from its own snapshot. Fit only the control group. Reserve entire, distinct polyline identities for the check group. Verify both groups against original coordinates. A result covers only the intersection of the reviewed source window and the convex support of verified point pairs in both frames. Sharing an axis name, block name or insertion point grants no lookup. Preserve original object and endpoint identity on projection.

**Failure.** Reject absent/conflicting identities, snapshot mismatches, nonunique geometry signatures, reused features, degenerate/reflected layouts, unsupported units/scale and residuals outside the declared tolerance. Beyond coverage, retain diagnostic matrix values with an explicit outside status. No extrapolated spatial qualification.

**Acceptance.** Exercise translation, rotation, approved scale, independent validation, negative scope and source cases with synthetic fixtures. Separately replay the reviewed project wall instances and native endpoints. Record matrices and the residual and coverage of every witness. Validate prior module contracts and frozen file digests.

### Replay

Run from the repository root with Python 3. Use a new output filename for each invocation.

```sh
python -B local-spatial-registration/resolve.py --input reviewed-request.json --output registration.json
python -B -m unittest discover -s local-spatial-registration/tests -v
```

`LocalCrossDisciplineRegistrationVersion = 1`. Supply the following fields in the request.

| Field | Evidence consumed |
|---|---|
| `project_id`, `source`, `target` | Each side has a pinned full ModelSpace report, the DWG, an optional manifest, ordered INSERT handles in `instance_path`, and one pinned definition probe per hop. Each pin has `path` and `sha256`. |
| `unit` on each side | Provide `name`, `status`, `source`. An approved physical unit also requires a pinned drawing/snapshot-specific project unit assumption in `record`. Native-only frames can establish drawing-coordinate correspondence at scale one. |
| `reviewed_frame_ids` | Ordered source and target hashes of the reviewed frame identities using Registry's canonical content hash. The frame includes drawing and report identities, ModelSpace, the complete INSERT path, definition snapshots and units. |
| `selections.controls`, `selections.checks` | Each entry names source and target native polyline handles and a zero-based vertex index. Match the ordered local vertices, layer, flags and bulges. Each polyline and point belongs to exactly one group. |
| `policy` | Set `source_window` to [xmin, ymin, xmax, ymax], `unit_relation`, positive `scale`, `basis` and a finite nonnegative `max_residual_target_units`. For `approved_scale`, supply a pinned `scale_approval` JSON containing the project, the ordered reviewed frame IDs, `status=approved_for_xy` and `target_units_per_source_unit`. |
| `queries` | Each query gives `reference`, `side`, `frame_id` and one or two native point references. A top-level straight carrier uses handle, empty parent path and start/end. A background feature uses handle, complete selected parent path and vertex index. |

Multiply a column vector [x,y,1] by `forward` for source WCS to target WCS, or by `inverse` for the opposite direction. Coordinates and residuals remain in the indicated frame's drawing units. The report includes both effective coverage polygons. A two-point query qualifies the straight chord only when both endpoints pass. A diagnostic projection can close exactly outside this area.

Witnesses in this version must share the ordered, serialized local geometry signature. An approved scale difference can be checked when that common definition geometry is instantiated at different scales. Independently redrawn or unit-converted definition vertices need additional correspondence evidence; this version will reject the pair. Both frames use positive-normal static INSERT chains.

The caller selects reviewed pins and local scope. Hashes check replay integrity against those inputs. They do not authenticate the issuer, certify a common publication date or establish survey accuracy. Recorded legacy bounds-getter failures remain visible separately from readable direct vertices. Geometry Connection supplies native vertices and INSERT transforms. Registry supplies drawing identity hashing and manifest verification. The regional inventory supplies rectangle membership. This module produces no Z transform or material quantity.

For reviewed native LINE witnesses, finite grid corners and clipped path intervals, use the [axis-line extension](AXIS-LINES.md).
