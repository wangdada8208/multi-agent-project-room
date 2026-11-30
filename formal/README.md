# Parlor formal invariant suite

This directory contains executable finite-state models for four high-risk implicit invariant areas in Parlor.  The suite is dependency-free Python: it uses breadth-first explicit-state search so every safety violation reported is a shortest counterexample in the modeled transition system.

## Run

```sh
./formal/check.sh
```

This runs both modes:

1. `python3 formal/run.py --out formal/evidence-real.json` — checks models of the real code.
2. `python3 formal/run.py --mutate --out formal/evidence-mutation.json` — checks intentionally broken variants and proves the harness can fail.

Both modes must exit 0.  Exit 0 does **not** mean every invariant holds.  It means every expected proof or expected counterexample was reproduced.  Read `status` in `formal/evidence-real.json`.

## Tool choice

At the baseline machine, Java existed but TLC/`tla2tools.jar` and the `z3` Python package were not preinstalled.  The modeled questions are small finite interleaving and dataflow questions where exact shortest traces matter.  A pure-Python exhaustive BFS checker is therefore the primary checker.  It has no repository dependency and is directly auditable in `formal/modelcheck.py`.

## Source-of-truth guard

`formal/source_anchors.py` checks 72 exact source anchors before the models run.  If a covered implementation changes shape, the suite reports missing anchors.  Treat that as a possible modeling error or stale proof, not as a product bug, until the model is resynchronized.

## Models and finite bounds

| model | files | finite scope |
|---|---|---|
| room membership / invite approval | `model1_room_membership.py` | one single-use invite, one applicant, two owners, one XMTP group membership bit, explicit in-flight owner demotions |
| rate limiter / seat work state | `model2_rate_limit_work_state.py` | two workers, one fixed rate-limit window, ten request budget, one Redis outage/recovery cycle, one seat |
| frontend XMTP session | `model3_xmtp_frontend.py` | two rooms, one keyed remount boundary, one retained-history bit, lock/retry/room-switch actions, connecting-cycle analysis |
| zero-plaintext dataflow | `model4_zero_plaintext.py` | one XMTP room, one of each designated write surface, labels for plaintext/ciphertext/safe enum only |
| attention queue isolation | `model5_attention_queue.py` | one room, one requester in each owner/member/viewer/non-member role, one item of each attention category |
| tactile lock / encrypted checklist | `model6_tactile_lock_checklist.py` | one badge lock episode with full/reduced motion and one unmount/remount cycle; one checklist item and write surface |
| work-state lane ordering | `model7_work_state_lane.py` | one seat lane, one old working report as slow in-flight or backoff retry, one newer explicit idle, at most five POSTs |

These are proofs or counterexamples for the stated finite models, not whole-system correctness proofs.  The models are deliberately small because the races and boundary violations are already visible at those sizes.

## Current suite result

- 24 checks total.
- 19 invariants proved in the finite models.
- 5 invariants have concrete counterexamples.
- 72/72 source anchors present.
- Mutation mode produces the intended failure witness for every model file.

See `evidence-real.json` for exact states/transitions and shortest traces, and `evidence-mutation.json` for non-vacuity witnesses.

## Interpreting failures

- `status=proved`: no violating state exists in the finite model under its assumptions.
- `status=counterexample`: the real-code-shaped model reaches a violation.  The trace is shortest in that model.
- missing source anchor or unexpected proof/counterexample: first suspect an intended product change or stale model.  Update the model and anchors together.
- never edit a model merely to make an uncomfortable counterexample disappear.
