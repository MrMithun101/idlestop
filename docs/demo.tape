# Rebuild with tests/integration/Demo.Dockerfile; synthetic data, no runtime network.
# https://github.com/charmbracelet/vhs/tree/v2.0.0
Require idlestop
Output docs/demo.gif
Set Shell bash
Set FontFamily "DejaVu Sans Mono"
Set FontSize 18
Set Width 1100
Set Height 560
Set Padding 20
Set Framerate 12
Set TypingSpeed 35ms
Set CursorBlink false
Env PS1 "$ "
Env TERM "xterm-256color"
Hide
Type "clear"
Enter
Show
Type "idlestop demo --price 2 --seconds 10"
Enter
Sleep 14s
