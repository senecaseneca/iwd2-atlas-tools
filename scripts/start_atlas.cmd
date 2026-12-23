@echo off
rem Atlas MCP + Tailscale Funnel, two windows. Close both windows to stop access. Turn off Cloudflare WARP first.
netstat -ano | findstr /c:"127.0.0.1:8765 " | findstr LISTENING >nul
if not errorlevel 1 (
  echo Atlas MCP is already running on port 8765. Close the old windows first.
  pause
  exit /b 1
)
rem after reboot Tailscale may be not connected yet ("NoState"): start the app and wait up to 60 s
if exist "%ProgramFiles%\Tailscale\tailscale-ipn.exe" start "" "%ProgramFiles%\Tailscale\tailscale-ipn.exe"
set n=0
:wait
tailscale status >nul 2>&1
if not errorlevel 1 goto ready
set /a n+=1
if %n% GEQ 30 (
  echo Tailscale is not connected. Open Tailscale, sign in or press Connect, then run this file again.
  pause
  exit /b 1
)
echo Waiting for Tailscale...
timeout /t 2 /nobreak >nul
goto wait
:ready
start "Atlas MCP" cmd /k py "%~dp0atlas_mcp.py" --dir "%~dp0..\.." --funnel
start "Tailscale Funnel" cmd /k "tailscale funnel reset & tailscale funnel 8765"
