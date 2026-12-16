# MVE draft consistency, export and worker lifecycle

Scope: `MveDraft` / `MveNode` / `MveEdge` writes, final export, the validation worker, generation. No schema change.

## Serialization design

All writers serialize on the **draft row** (`SELECT ... FOR UPDATE` via `_lock_mve_draft`, inside `transaction.atomic`):

| Writer | Lock |
|---|---|
| `UpdateMveDraft`, `AddMveNode`, `UpdateMveNode`, `DeleteMveNode`, `AddMveEdge`, `DeleteMveEdge` | yes (whole mutation is one transaction; no network call inside) |
| `ExportMveOpenTideYaml` SAVE / APPEND_WORKBENCH / PUSH_GIT | yes: validate + preflight + compile + EXPORTED claim in one transaction |
| `ExportMveOpenTideYaml` PREVIEW | no (read-only; reflects the draft as of the read) |
| `CreateWorkbenchFromMve` | lock only for the final create + EXPORTED claim; context build and optional AI enrichment run first, unlocked. Refused (nothing created) if the draft changed meanwhile |
| Validation worker | matching runs unlocked; the result is applied in one short locked transaction |
| `GenerateMveDetectionRule` | provider call unlocked; the lifecycle advance is one conditional `UPDATE` |

Node/edge content writes bump `MveDraft.updated_at` (position-only saves do not). That makes `updated_at` the content version for the worker, generation and the optional UI precondition.

### Worker
* Never writes the draft when it is EXPORTED (status and summary untouched; the run records `draft_not_updated`).
* If `updated_at` moved during matching, the result is discarded and the run is FAILED ("Draft changed during validation ... Start validation again."). A stale result is never attached to changed content.

### Generation
`DRAFT`/`MODELED` -> `GENERATION_READY` only if the row still has that status **and** the `updated_at` read at the start; otherwise the status is left alone and a warning is returned. It cannot overwrite EXPORTED/VALIDATED.

### Final export and Git (PUSH_GIT)
Order: lock -> validate -> compile -> **claim EXPORTED** -> commit -> push (no lock, no transaction). Because the draft is already immutable during the push, the pushed bytes equal the frozen content. If the push raises, the claim is released (restored to the prior status) only if the row is still EXPORTED at the version we wrote.

Limits that remain (cannot be closed from this service):
* Git is not transactional. A process crash after commit and before the push leaves the draft EXPORTED with no commit; re-running PUSH_GIT on an EXPORTED draft republishes the same deterministic YAML.
* A push that succeeds server-side but whose response is lost is reported as failed and the claim is released; the file may then exist in Git while the draft is editable. Re-export overwrites the same path.
* APPEND_WORKBENCH is DB-only and atomic with the claim (the target Workbench row is locked too).
* SQLite (tests) ignores `FOR UPDATE`; contention is covered by tests injecting the competing write at the interleaving point and by asserting the lock is taken.

## Export timing (final export only)
Final export and PREVIEW refuse (preview reports the same errors; it writes nothing):
* `span_default_conflict`: draft span is the legacy default 800 and `time_window_logic.max_total_span_ms` differs.
* `span_default_gap_only`: sequence window, draft span 800, only `max_inter_step_gap_ms` authored.
* `invalid_combination`: gap larger than the exported span when no nested span exists.
Non-800 mismatches were already `span_conflict`. Generation keeps its non-blocking handling of 800 vs nested (its specification reports the conflict and picks neither). Values are never rewritten.

## Repair
The MVE flow does not call repair: `GenerateMveDetectionRule` calls `engine.generate_rule` directly (`backend/playbooks/schema.py`). The only caller of `repair_rule_with_validation_feedback` is the async worker `services/ai_generation_worker._run_generate_rule`, and its prompt does not carry the MVE specification. No flow queues it with an MVE context today (`mve_detection_specification` is built only by `_build_mve_generation_context`), but that function now never repairs a context containing `mve_detection_specification`; the invalid result stays advisory. Regression-tested.

## Optimistic precondition
`UpdateMveDraft` and `UpdateMveNode` accept an optional `expectedUpdatedAt`; a mismatch refuses the edit ("changed since you loaded it"). Omitted = previous behavior. The frontend is **not** wired yet (deferred: it needs the loaded `updatedAt` on every editor save path, including autosave and drag).
