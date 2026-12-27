# slidep 入口 shim —— 模板见 scripts/slidep/slidep-shim.js。
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$entry = Join-Path $here "node_modules/@tencent/slidep/dist/index.js"
if (Test-Path $entry) {
    & (Join-Path $here "node.exe") $entry @args
    exit $LASTEXITCODE
}
$statusFile = Join-Path $here ".slidep-status"
$status = ""
if (Test-Path $statusFile) { $status = [string](Get-Content $statusFile -TotalCount 1) }
if ($status -eq "failed:network") {
    [Console]::Error.WriteLine("slidep: failed to download the presentation engine (network unavailable).`nAsk the user to check the network connection and restart the application, then retry.`nDo not install slidep with npm install - it is managed by the application.")
} elseif ($status -like "failed:*") {
    [Console]::Error.WriteLine("slidep: failed to install the presentation engine.`nAsk the user to restart the application, then retry.`nDo not install slidep with npm install - it is managed by the application.")
    [Console]::Error.WriteLine("reason: " + $status.Substring(7))
} else {
    [Console]::Error.WriteLine("slidep: the presentation engine is still being prepared in the background (usually within 1 minute).`nPlease retry this command shortly.`nDo not install slidep with npm install - it is managed by the application.")
}
exit 69
