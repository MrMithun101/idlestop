# Reproduce the README GIF

[demo.gif](demo.gif) records the real installed CLI using [demo.tape](demo.tape), official [VHS 2.0.0](https://github.com/charmbracelet/vhs/releases/tag/v2.0.0), ffmpeg and DejaVu Sans Mono. It uses the offline `training_then_forgotten` scenario and a hypothetical $2/hour price. FakeClock advances ten simulated hours in about ten seconds of playback. The CLI reports $15.00 estimated qualified-idle waste and $14.67 estimated would-have-saved. No GPU, account, user config, hooks, notification or provider calls are involved.

With idlestop installed and VHS 2.0.0/ffmpeg on PATH, from the repository root:

```sh
vhs docs/demo.tape
```

The tape fixes terminal size, font, cadence and typing speed. Fonts/encoder versions can change pixels; this is a reproducible procedure, not a byte-identical video guarantee. Do not install recording dependencies in idlestop's runtime package.

The manual [Record offline demo workflow](../.github/workflows/demo.yml) downloads the official VHS release, verifies its published SHA-256 checksum, explicitly installs ffmpeg/fonts, installs idlestop normally and uploads the GIF plus a final-frame PNG as an artifact. It never commits or publishes the generated file automatically. A maintainer can dispatch it, inspect/download the artifact and commit the GIF separately.

The current GIF was recorded by [run 47707616044](https://github.com/MrMithun101/idlestop/actions/runs/47707616044), source `ebb69a082fc1a6fe8ccaa54225f869f88f71afee`, then visually reviewed at 1100×560. Its SHA-256 is `fb6d12a5a45278f59507d3ec70887927ba1b07defa8406ab50539586ba8c7e59`. Later release/documentation changes do not change the demonstrated runtime behavior. The recording has a synthetic-data caption in the README; it is not evidence of a physical GPU or real cloud stop.
