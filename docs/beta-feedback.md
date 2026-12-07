# Supervised beta invitation and feedback

## Invitation draft

This copy is for the project owner to send through an agreed channel; it is not evidence that anyone has been invited or enrolled.

> I’m looking for three to five people who already rent NVIDIA GPUs to try idlestop in supervised monitoring-only mode. It watches actual GPU activity and reports estimated idle cost. This beta will not enable shutdown for your workload. I’ll provide one reviewed candidate, accessible documentation and help with setup. Use a GPU session you were already planning; there is no need to buy a new rental for the test. I’d like candid feedback on confusing setup, surprising idle classifications, useful warnings and whether your current scripts already solve this. You can send notes privately through this channel, with no secrets or raw workload data. Would you be interested?

## Before a session

The supervisor records a voluntary anonymous code, candidate version/wheel hash, the user's existing workload category and the agreed feedback channel. Keep contact details out of the repository. Supply the pinned package/manual, explain dry run, confirm the tester can stop monitoring, and agree how they will end their rental. Independent testers do not receive instructions to enable enforcement.

## Feedback form

Copy the form below and fill only the parts you observed. A skipped step is **not run**, not a pass. Dates/times with a timezone help align samples; share only sanitized notes.

| Field | Your observation |
| --- | --- |
| Anonymous tester code | |
| Package version / reviewed wheel SHA-256 | |
| Python, OS, GPU model/count, driver | |
| Provider and public template/image name or digest | |
| Existing workload category; rough session duration | |
| Monitoring mode confirmed DRY RUN / provider none | |
| Install/setup time and first confusing step | |
| Comparison with NVIDIA readings; timestamps | |
| Training/evaluation/checkpoint behavior | |
| Inference burst/gap behavior | |
| Download rate/keep-alive behavior, if observed | |
| Pause/resume/monitor-stop behavior | |
| Unexpected idle classification and what was happening | |
| Phone test/idle warning actually seen, if configured | |
| Were timing and dollar estimates understandable? | |
| What would prevent you trusting optional stopping? | |
| Existing scripts/provider timers: already adequate, or what is missing? | |
| Would you use it again? Why or why not? | |
| Most useful improvement / blocking issue | |

A useful report can be one concrete problem plus the version, setup step and expected versus observed behavior. Keep credentials, topics, webhook URLs, environment dumps, private model/dataset names, full process command lines and raw API bodies out. Do not send the whole database or event log unless a separate, scoped review has been agreed.

## Supervisor follow-up

Acknowledge the report in the agreed channel, reproduce a suspected issue on disposable/synthetic state where possible, and record confirmed issues separately from hypotheses. Do not dismiss an unexpected idle classification because an automated test passes. Assign a new candidate version if a repair changes the artifact; do not overwrite the old package or silently switch testers to moving main.

Track invited, opted-in, installed and completed feedback separately. Three to five prepared invitation slots do not mean three to five independent users have validated the product. No invitations/messages are sent by this form.
