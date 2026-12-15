@echo off
REM The hidden bash for the hermes terminal tool. It runs the real bash
REM with a console of its own, hidden, so the user's terminal window is
REM never involved and its title never flickers.
set "HERMES_GIT_BASH_PATH=C:\Users\Kashy\asi_discovery\hidden_bash.cmd"
set "HERMES_HIDDEN_BASH=C:\Users\Kashy\asi_discovery\hidden_bash.py"
C:\Users\Kashy\AppData\Local\Programs\Python\Python313\python.exe C:\Users\Kashy\asi_discovery\hidden_bash.py %*
