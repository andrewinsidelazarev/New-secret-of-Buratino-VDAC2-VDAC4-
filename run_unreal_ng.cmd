@echo off
setlocal
set "SPG=%~dp0Build\Buratino_VDAC2_4.spg"
set "UNREAL=E:\zx\unreal-ng\build-win\bin\unreal-qt.exe"
set "MODEL=TSL-VDAC2"
if /I "%~1"=="vdac4" set "MODEL=TSL-VDAC4"
if /I "%~1"=="TSL-VDAC4" set "MODEL=TSL-VDAC4"
if not exist "%SPG%" (
  echo Build\Buratino_VDAC2_4.spg not found. Run tools\build.py first.
  exit /b 1
)
if not exist "%UNREAL%" (
  echo Unreal-NG not found at "%UNREAL%".
  exit /b 1
)
set "LUA=%~dp0Build\launch_unreal_ng.lua"
set "SPG_LUA=%SPG:\=/%"
(
  echo take_control(^)
  echo local r1 = action("mach.start", true, { model = "%MODEL%", replace = true, select = true }^)
  echo assert(r1 and r1.ok, "mach.start failed: " .. tostring(r1 and r1.message^)^)
  echo local r2 = action("media.open", true, { path = "%SPG_LUA%", kind = "snapshot", switch_model = false }^)
  echo assert(r2 and r2.ok, "media.open failed: " .. tostring(r2 and r2.message^)^)
  echo release_control(^)
) > "%LUA%"
start "" /D "E:\zx\unreal-ng\build-win\bin" "%UNREAL%" --script "%LUA%"
