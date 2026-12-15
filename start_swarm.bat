@echo off
REM The ASI swarm supervisor: starts every service and restarts any that dies.
REM The launcher detaches the supervisor from this shell, so the swarm
REM outlives the session and the reboot.
cd /d C:\Users\Kashy\asi_discovery
C:\Users\Kashy\AppData\Local\Programs\Python\Python313\python.exe C:\Users\Kashy\asi_discovery\start_swarm.py >> C:\Users\Kashy\asi_discovery\logs\launcher.log 2>&1
