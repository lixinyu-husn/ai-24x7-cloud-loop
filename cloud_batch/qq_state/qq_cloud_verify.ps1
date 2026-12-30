param([string]$Uins = '3352108684,3928814911')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$qqex = "${env:ProgramFiles}\Tencent\QQNT\QQ.exe"
if (-not (Test-Path $qqex)) { $qqex = "${env:ProgramFiles(x86)}\Tencent\QQNT\QQ.exe" }
$flags = "$env:APPDATA\QQ\launch-flags.json"
'{"mergeRenderProcess":false}' | Set-Content -Path $flags -Encoding ascii
Start-Process -FilePath $qqex -ArgumentList '--force-renderer-accessibility' | Out-Null
Start-Sleep -Seconds 18
$root = [System.Windows.Automation.AutomationElement]::RootElement
$wc = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, 'Chrome_WidgetWin_1')
foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $wc)) {
  try {
    $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    $btn = $null; $add = $null
    foreach ($e in $all) {
      try {
        $c = $e.Current.ClassName
        if ($c -match 'login-btn') { $btn = $e }
        if ($c -match 'add-account-btn') { $add = $e }
      } catch {}
    }
    if ($btn -and -not $add) {
      Write-Output ('UIA_LOGIN_WINDOW name=' + $w.Current.Name + ' all=' + $all.Count)
      try { $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); Write-Output 'UIA_INVOKED_LOGIN'; Start-Sleep -Seconds 25 } catch {}
    }
  } catch {}
}
$ok = @()
foreach ($u in $Uins.Split(',')) {
  $db = "$env:APPDATA\QQ\Partitions\qqnt_$u\IndexedDB\app_._0.indexeddb.leveldb\000003.log"
  if (Test-Path $db) {
    $fi = Get-Item $db
    $age = ((Get-Date) - $fi.LastWriteTime).TotalSeconds
    Write-Output ("STATE uin=$u bytes=" + $fi.Length + " age_s=" + [int]$age)
    if ($fi.Length -gt 100000 -and $age -lt 1800) { $ok += $u }
  } else { Write-Output ("STATE uin=$u MISSING") }
}
if ($ok.Count -gt 0) { Write-Output ('LOGIN_OK_UIN=' + ($ok -join ',')) } else { Write-Output 'LOGIN_OK_UIN=NONE' }
