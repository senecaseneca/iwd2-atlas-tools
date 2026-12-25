@echo off
rem publish_db.cmd [steps]  - rebuild Atlas DBs and upload them to the PRIVATE repo iwd2-atlas-data (one commit, force).
rem Example: repo\scripts\publish_db.cmd cre     (rebuild cre + manifest, then upload)
rem Without arguments: only refresh the manifest and upload. Run "git -C repo pull" first.
setlocal
set "ROOT=%~dp0..\.."
set "STEPS=manifest"
if not "%~1"=="" set "STEPS=%*,manifest"
set "STEPS=%STEPS: =,%"
py "%~dp0rebuild_all.py" --game "C:\Games\Icewind Dale 2 (ReBuild)" --dir "%ROOT%" --export C:\Games\IWD2_Atlas_Raw --only %STEPS% || exit /b 1
set "U=%TEMP%\atlas_data_%RANDOM%%RANDOM%"
mkdir "%U%" || exit /b 1
for %%f in (atlas atlas_2da atlas_are atlas_bcs atlas_bif atlas_cre atlas_dlg atlas_edges atlas_ext atlas_ids atlas_links atlas_lua atlas_manifest atlas_spl) do copy "%ROOT%\%%f.db" "%U%\" >nul || exit /b 1
echo Atlas DB snapshot (private repo; contains game text; do not publish)> "%U%\README.txt"
git -C "%U%" init -q -b main || exit /b 1
git -C "%U%" add -A || exit /b 1
git -C "%U%" commit -q -m "Atlas DB snapshot" || exit /b 1
git -C "%U%" push -f https://github.com/senecaseneca/iwd2-atlas-data main || exit /b 1
echo OK: uploaded
