@ECHO OFF
REM slidep 入口 shim —— 模板见 scripts/slidep/slidep-shim.js。
SETLOCAL
SET "SLIDEP_ENTRY=%~dp0node_modules\@tencent\slidep\dist\index.js"
IF NOT EXIST "%SLIDEP_ENTRY%" GOTO notready
"%~dp0node.exe" "%SLIDEP_ENTRY%" %*
EXIT /B %ERRORLEVEL%
:notready
SET "SLIDEP_STATUS=none"
IF EXIST "%~dp0.slidep-status" SET /P SLIDEP_STATUS=<"%~dp0.slidep-status"
IF "%SLIDEP_STATUS%"=="failed:network" GOTO network
IF "%SLIDEP_STATUS:~0,7%"=="failed:" GOTO failed
ECHO slidep: the presentation engine is still being prepared in the background ^(usually within 1 minute^). 1>&2
ECHO Please retry this command shortly. 1>&2
ECHO Do not install slidep with npm install - it is managed by the application. 1>&2
EXIT /B 69
:network
ECHO slidep: failed to download the presentation engine ^(network unavailable^). 1>&2
ECHO Ask the user to check the network connection and restart the application, then retry. 1>&2
ECHO Do not install slidep with npm install - it is managed by the application. 1>&2
EXIT /B 69
:failed
ECHO slidep: failed to install the presentation engine. 1>&2
ECHO Ask the user to restart the application, then retry. 1>&2
ECHO Do not install slidep with npm install - it is managed by the application. 1>&2
ECHO reason: %SLIDEP_STATUS:~7% 1>&2
EXIT /B 69
