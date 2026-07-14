@echo off
setlocal
echo === Claude Code / Codex Traffic Light — Hook Setup ===
echo.

REM 1) Install the hook script to the global location referenced by the configs.
set "HOOKS_DIR=%USERPROFILE%\.claude\hooks"
if not exist "%HOOKS_DIR%" mkdir "%HOOKS_DIR%"
copy /Y "%~dp0.claude\hooks\traffic-update.ps1" "%HOOKS_DIR%\traffic-update.ps1" >nul
echo [ok] traffic-update.ps1 -^> %HOOKS_DIR%

REM 2) Generate a hooks config with the correct absolute path for this machine.
powershell -NoProfile -Command ^
  "(Get-Content '%~dp0.claude\settings.json' -Raw) -replace 'C:\\\\Users\\\\69446', ($env:USERPROFILE -replace '\\','\\') | Set-Content -Encoding UTF8 '%USERPROFILE%\.claude\traffic-hooks.generated.json'"
echo [ok] hooks config generated -^> %USERPROFILE%\.claude\traffic-hooks.generated.json

echo.
echo NEXT STEPS (Claude Code):
echo   Merge the "hooks" section of traffic-hooks.generated.json into
echo   %USERPROFILE%\.claude\settings.json  (create it if missing),
echo   then RESTART every Claude Code session (hooks do not hot-reload).
echo.
echo NEXT STEPS (Codex, optional):
echo   1. Add to %USERPROFILE%\.codex\config.toml:   [features] hooks = true
echo   2. Copy codex\hooks.json to %USERPROFILE%\.codex\hooks.json
echo      (fix the traffic-update.ps1 path inside if your user dir differs)
echo   3. Run codex in a terminal, type /hooks, Trust all, exit.
echo   4. Reload the VS Code window.
echo.
echo Finally start the light: double-click start_traffic_light.cmd
pause
