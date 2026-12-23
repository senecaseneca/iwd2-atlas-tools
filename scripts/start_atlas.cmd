@echo off
rem Atlas MCP + Tailscale Funnel, two windows. Close both windows to stop access. Turn off Cloudflare WARP first.
netstat -ano | findstr /c:"127.0.0.1:8765 " | findstr LISTENING >nul
if not errorlevel 1 (
  echo Atlas MCP is already running on port 8765. Close the old windows first.
  pause
  exit /b 1
)
start "Atlas MCP" cmd /k py "%~dp0atlas_mcp.py" --dir "%~dp0..\.." --funnel
start "Tailscale Funnel" cmd /k "tailscale funnel reset & tailscale funnel 8765"
