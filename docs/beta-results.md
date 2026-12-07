# Supervised beta evidence record

**Initial status: pending live observations and independent-user feedback.** This is a record template, not a successful trial. Automated acceptance is simulated. Populate actual results only after the owner/tester returns sanitized observations. Do not infer a result from a prepared command or a notification/provider acknowledgement.

## Candidate identity

| Field | Observed value |
| --- | --- |
| Trial code and date/timezone | Not recorded |
| Package version | Target 0.1.2b1; confirm installed value |
| Wheel SHA-256 / reviewed source revision | Not recorded |
| Package/manual access worked without private GitHub | Not run |
| Python / OS / NVIDIA driver | Not recorded |
| GPU model / assigned and visible counts | Not recorded |
| Public template/image name and digest | Not recorded |
| Backend, container/process visibility limitations | Not recorded |
| Verified persistent mount/type and checkpoint location | Not recorded |
| Actual whole-pod rate and source/date | Not recorded |

Keep actual provider IDs privately with the owner, not in this shared record. A sanitized trial code can identify which record refers to the same pod across restart.

## Disposable RunPod sequence

Use result values **not run**, **pass observed**, **failed**, or **inconclusive**, plus a short sanitized observation and timestamp.

| Check | Result | Observation / independent evidence |
| --- | --- | --- |
| Correct target/assignment and safe persistent state | Not run | |
| NVIDIA comparison: training | Not run | |
| NVIDIA comparison: inference and gaps | Not run | |
| Download protection and measured rate | Not run | |
| Configured process keep-alive / visibility | Not run | |
| Idle transition and useful estimated-cost explanation | Not run | |
| Phone setup test actually displayed | Not run | |
| NOOP: hook marker and no real stop/action record | Not run | |
| Early warning cancellation and cancellation push | Not run | |
| Pause acknowledged before dispatch | Not run | |
| Real enforcing hook failure: abort and pod still RUNNING | Not run | |
| Marker hook succeeds in allowed stop flow | Not run | |
| Warning and stopping pushes actually displayed | Not run | |
| Correct disposable pod stopped in provider console | Not run | |
| Same pod deliberately started in console, GPU count rechecked | Not run | |
| Marker and intended monitoring history survive | Not run | |
| Estimates understood; remaining storage costs recorded | Not run | |
| Defaults restored; representative longer workload observed | Not run | |
| Monitor closed / rental handled intentionally by owner | Not run | |

Record shortened-trial settings separately from normal defaults and include actual observation durations. One successful template/GPU/driver combination supports only that setup. Note missing final acknowledgement/push as unknown when the sender stops before persisting it; do not convert it to a false failure or a confirmed success. Provider console and retained state are separate observations.

## Independent dry-run users

Initial enrollment and completed-feedback count: **zero recorded**. The rows below are capacity, not enrolled people. Keep contact details in the invitation channel, not this repository.

| Anonymous code | Invited / opted in | Installed reviewed candidate | Normal workload session | Useful feedback returned | Blocking issue |
| --- | --- | --- | --- | --- | --- |
| T01 | Not recorded | Not run | Not run | Not received | Unknown |
| T02 | Not recorded | Not run | Not run | Not received | Unknown |
| T03 | Not recorded | Not run | Not run | Not received | Unknown |
| T04 (optional) | Not recorded | Not run | Not run | Not received | Unknown |
| T05 (optional) | Not recorded | Not run | Not run | Not received | Unknown |

## Issues and readiness

For each reported issue, record candidate version, expected/observed behavior, reproduction status, severity/impact, fix revision, replacement candidate if any, and retest result. Do not mark hypotheses fixed without reproduction or explainable evidence.

Supervised-beta preparation can be complete while this record remains pending. A broader release needs documented live RunPod acceptance, usable package/docs access, actual independent-user operation/feedback, resolved blockers and truthful provider claims. AWS/GCP/Vast remain mocked-only until separately observed. Production PyPI is a separate explicit action.
