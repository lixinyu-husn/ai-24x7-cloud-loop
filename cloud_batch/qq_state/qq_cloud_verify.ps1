param([string]$Uins = '3352108684,3928814911')
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function Snap($u) {
  $db = "$env:APPDATA\QQ\Partitions\qqnt_$u\IndexedDB\app_._0.indexeddb.leveldb\000003.log"
  if (-not (Test-Path $db)) { return 'MISSING' }
  $fi = Get-Item $db
  $h = (Get-FileHash -Algorithm SHA256 $db).Hash.Substring(0,16)
  return ($fi.Length.ToString() + '|' + $fi.LastWriteTimeUtc.Ticks.ToString() + '|' + $h)
}

$before = @{}
foreach ($u in $Uins.Split(',')) { $before[$u] = Snap $u; Write-Output ("BEFORE uin=$u " + $before[$u]) }

$qqex = "${env:ProgramFiles}\Tencent\QQNT\QQ.exe"
if (-not (Test-Path $qqex)) { $qqex = "${env:ProgramFiles(x86)}\Tencent\QQNT\QQ.exe" }
'{"mergeRenderProcess":false}' | Set-Content "$env:APPDATA\QQ\launch-flags.json" -Encoding ascii
$p = Start-Process -FilePath $qqex -ArgumentList '--force-renderer-accessibility' -PassThru
Write-Output ("LAUNCHED_PID=" + $p.Id)
Start-Sleep -Seconds 20

$root = [System.Windows.Automation.AutomationElement]::RootElement
$wc = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, 'Chrome_WidgetWin_1')
$loginWin = $false; $maxAll = 0; $title = ''
foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $wc)) {
  try {
    if (-not $w.Current.IsOffscreen) { $title = $w.Current.Name }
    $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    if ($all.Count -gt $maxAll) { $maxAll = $all.Count }
    foreach ($e in $all) {
      try { if ($e.Current.ClassName -match 'login-btn|add-account-btn|q-input__inner') { $loginWin = $true } } catch {}
    }
  } catch {}
}
Write-Output ("UIA loginwin=" + $loginWin + " max_controls=" + $maxAll + " title=" + $title)

if ($loginWin) {
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $wc)) {
    try {
      $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      $btn = $null
      foreach ($e in $all) { try { if ($e.Current.ClassName -match 'login-btn') { $btn = $e } } catch {} }
      if ($btn) {
        try { $btn.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); Write-Output 'UIA_INVOKED_LOGIN'; Start-Sleep -Seconds 30 } catch {}
        break
      }
    } catch {}
  }
}

$ok = @()
foreach ($u in $Uins.Split(',')) {
  $after = Snap $u
  $changed = ($after -ne $before[$u])
  Write-Output ("AFTER uin=$u " + $after + " changed=" + $changed)
  if ($changed) { $ok += $u }
}
if ($ok.Count -gt 0) { Write-Output ('LOGIN_OK_UIN=' + ($ok -join ',')) } else { Write-Output 'LOGIN_OK_UIN=NONE' }
