# Official QQ NT client password login for cloud runner.
# Credentials come only from GitHub Actions secrets (QQ_UIN_1/QQ_PASS_1/QQ_UIN_2/QQ_PASS_2).
# Never logs plaintext passwords; never uses third-party plugins or protocol bots.
param(
  [string]$OutDir = "$env:GITHUB_WORKSPACE\cloud_batch\runtime",
  [string]$QqExe = ''
)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class QqPwWin {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Write-Log([string]$msg) { Write-Host ('[QQ_PW] ' + $msg) }

function Get-QqPids {
  return @(Get-Process QQ -ErrorAction SilentlyContinue | ForEach-Object { [uint32]$_.Id })
}

function Get-QqWindows {
  $pids = Get-QqPids
  $list = New-Object System.Collections.Generic.List[Object]
  $cb = [QqPwWin+EnumWindowsProc]{
    param($h, $l)
    $pidOut = [uint32]0
    [void][QqPwWin]::GetWindowThreadProcessId($h, [ref]$pidOut)
    if ($pids -contains $pidOut) {
      $sb = New-Object System.Text.StringBuilder 256
      [void][QqPwWin]::GetWindowText($h, $sb, 256)
      $r = New-Object QqPwWin+RECT
      [void][QqPwWin]::GetWindowRect($h, [ref]$r)
      $w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top
      $vis = [QqPwWin]::IsWindowVisible($h)
      $onscreen = ($r.Right -gt 0 -and $r.Bottom -gt 0 -and $r.Left -lt 3840 -and $r.Top -lt 2160)
      if ($vis -and $onscreen -and $w -ge 240 -and $ht -ge 240) {
        $list.Add([PSCustomObject]@{ Handle=$h; Pid=$pidOut; Title=$sb.ToString(); Rect=$r; Width=$w; Height=$ht })
      }
    }
    return $true
  }
  [void][QqPwWin]::EnumWindows($cb, [IntPtr]::Zero)
  return $list
}

function Save-Shot([string]$name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $p = Join-Path $OutDir $name
  $bmp.Save($p, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  return $p
}

function Find-UiaByName([string]$rootHandle, [string[]]$names) {
  # Search UI Automation tree of the QQ login window for a clickable element matching known labels.
  $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$rootHandle)
  if ($null -eq $root) { return $null }
  $cond = [System.Windows.Automation.Condition]::TrueCondition
  $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
  foreach ($pat in $names) {
    foreach ($el in $all) {
      try {
        $n = $el.Current.Name
        if ($n -and ($n -match $pat)) { return $el }
      } catch {}
    }
  }
  return $null
}

function Invoke-UiaClick([System.Windows.Automation.AutomationElement]$el) {
  if ($null -eq $el) { return $false }
  try {
    $ip = $el.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $ip.Invoke()
    return $true
  } catch {}
  try {
    $el.SetFocus()
    Start-Sleep -Milliseconds 150
    [QqPwWin]::keybd_event(0x0D, 0, 0, [UIntPtr]::Zero)
    [QqPwWin]::keybd_event(0x0D, 0, 2, [UIntPtr]::Zero)
    return $true
  } catch {}
  try {
    $rc = $el.Current.BoundingRectangle
    $cx = [int]($rc.X + $rc.Width / 2)
    $cy = [int]($rc.Y + $rc.Height / 2)
    if ($cx -gt 0 -and $cy -gt 0 -and $rc.Width -gt 0) {
      [void][QqPwWin]::SetCursorPos($cx, $cy)
      Start-Sleep -Milliseconds 100
      [QqPwWin]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
      [QqPwWin]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
      return $true
    }
  } catch {}
  return $false
}

function Send-Text([string]$text) {
  # Clipboard paste avoids IME and special-character loss for passwords.
  [System.Windows.Forms.Clipboard]::SetText($text)
  Start-Sleep -Milliseconds 120
  [QqPwWin]::keybd_event(0x11, 0, 0, [UIntPtr]::Zero)   # Ctrl down
  [QqPwWin]::keybd_event(0x56, 0, 0, [UIntPtr]::Zero)   # V down
  [QqPwWin]::keybd_event(0x56, 0, 2, [UIntPtr]::Zero)   # V up
  [QqPwWin]::keybd_event(0x11, 0, 2, [UIntPtr]::Zero)   # Ctrl up
  Start-Sleep -Milliseconds 180
}

function Dismiss-Dialogs {
  for ($i = 0; $i -lt 4; $i++) {
    $wins = Get-QqWindows | Where-Object { $_.Width -lt 620 -and $_.Height -lt 420 }
    if ($wins.Count -eq 0) { return }
    foreach ($w in $wins) {
      if ($w.Title -match '无法访问|个人文件夹|提示|确认|更新') {
        [void][QqPwWin]::SetForegroundWindow($w.Handle)
        Start-Sleep -Milliseconds 200
        [QqPwWin]::keybd_event(0x0D, 0, 0, [UIntPtr]::Zero)
        [QqPwWin]::keybd_event(0x0D, 0, 2, [UIntPtr]::Zero)
        Write-Log ('DISMISS_DIALOG=' + $w.Title)
        Start-Sleep -Milliseconds 400
      }
    }
  }
}

function Ensure-OfficialQq {
  if ($QqExe -and (Test-Path $QqExe)) { return $QqExe }
  $found = @('C:\Program Files\Tencent\QQNT\QQ.exe', 'C:\Program Files (x86)\Tencent\QQNT\QQ.exe') |
    Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($found) { return $found }
  $candidates = @()
  if ($env:QQ_SETUP_URL) { $candidates += $env:QQ_SETUP_URL }
  $cfg = $null
  try { $cfg = Invoke-RestMethod -Uri 'https://qq-web.cdn-go.cn/im.qq.com_new/latest/rainbow/pcConfig.json' -UseBasicParsing -TimeoutSec 25 } catch {}
  if ($cfg -and $cfg.Windows.ntDownloadX64Url) {
    $u = $cfg.Windows.ntDownloadX64Url
    $p = ([Uri]$u).AbsolutePath
    $candidates += @($u, ('https://dldir1.qq.com' + $p), ('https://dldir1v6.qq.com' + $p), ('https://qqdl.gtimg.cn' + $p))
  }
  $inst = Join-Path $env:RUNNER_TEMP 'qq_official.exe'
  $hdr = @{}
  if ($env:GITHUB_TOKEN) { $hdr['Authorization'] = 'Bearer ' + $env:GITHUB_TOKEN }
  foreach ($u in $candidates) {
    try {
      $privateAsset = $env:QQ_SETUP_URL -and ($u -eq $env:QQ_SETUP_URL) -and ($u -match 'api\.github\.com')
      $isSetupUrl = $env:QQ_SETUP_URL -and ($u -eq $env:QQ_SETUP_URL)
      if (-not $privateAsset -and -not $isSetupUrl) {
        $r = Invoke-WebRequest -Uri $u -Method Head -UseBasicParsing -TimeoutSec 20
        $clRaw = @($r.Headers['Content-Length'])[0]
        $clNum = 0
        [void][int]::TryParse([string]$clRaw, [ref]$clNum)
        if (-not ([int]$r.StatusCode -eq 200 -and $clNum -gt 10000000)) { continue }
      }
      if ($privateAsset) {
        Invoke-WebRequest -Uri $u -OutFile $inst -UseBasicParsing -Headers ($hdr + @{'Accept'='application/octet-stream'}) -TimeoutSec 600
      } else {
        Invoke-WebRequest -Uri $u -OutFile $inst -UseBasicParsing -TimeoutSec 600
      }
      if ((Get-Item $inst).Length -gt 100000000) {
        Write-Log ('OFFICIAL_INSTALLER=' + $u)
        Start-Process -FilePath $inst -ArgumentList '/S' -Wait
        break
      }
    } catch { Write-Log ('CDN_SKIP=' + $_.Exception.Message) }
  }
  return @('C:\Program Files\Tencent\QQNT\QQ.exe', 'C:\Program Files (x86)\Tencent\QQNT\QQ.exe') |
    Where-Object { Test-Path $_ } | Select-Object -First 1
}

function Click-Point([int]$x, [int]$y) {
  if ($x -le 0 -or $y -le 0) { return }
  [void][QqPwWin]::SetCursorPos($x, $y)
  Start-Sleep -Milliseconds 120
  [QqPwWin]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [QqPwWin]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Start-Sleep -Milliseconds 180
}

function Get-UiaByType([string]$rootHandle, [string]$typeName) {
  $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$rootHandle)
  if ($null -eq $root) { return @() }
  $ct = [System.Windows.Automation.ControlType]::$typeName
  $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, $ct)
  return @($root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond))
}

function Set-UiaValue($el, [string]$value) {
  if ($null -eq $el) { return $false }
  try {
    $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $vp.SetValue($value)
    return $true
  } catch {}
  [void](Invoke-UiaClick $el)
  Send-Text $value
  return $true
}

function Fill-Password([string]$rootHandle, [string]$pass, [int]$px, [int]$py) {
  $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$rootHandle)
  if ($null -ne $root) {
    $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($el in $all) {
      $n = ''; $ct = ''
      try { $n = $el.Current.Name; $ct = $el.Current.ControlType.ProgrammaticName } catch {}
      if ($n -match '记住密码|自动登录') { continue }
      if (($n -match '输入QQ密码|请输入密码|^密码$') -or ($ct -match 'Password')) {
        try {
          $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
          $vp.SetValue($pass)
          Write-Log ('PASS_SET_UIA=' + $ct + '|' + $n)
          return $true
        } catch {}
        Write-Log ('PASS_CANDIDATE_NO_VALUE=' + $ct + '|' + $n)
      }
    }
  }
  Click-Point $px $py
  try {
    [System.Windows.Forms.Clipboard]::SetText($pass)
    [QqPwWin]::keybd_event(0x11, 0, 0, [UIntPtr]::Zero)
    [QqPwWin]::keybd_event(0x56, 0, 0, [UIntPtr]::Zero)
    [QqPwWin]::keybd_event(0x56, 0, 2, [UIntPtr]::Zero)
    [QqPwWin]::keybd_event(0x11, 0, 2, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 250
  } catch {}
  [System.Windows.Forms.SendKeys]::SendWait($pass)
  Write-Log 'PASS_SET_CLIPBOARD_SENDKEYS'
  return $true
}

function Test-UinLoggedIn([string]$uin) {
  if (-not $uin) { return $false }
  $profile = Join-Path $env:APPDATA ('QQ\' + $uin)
  if (Test-Path $profile) {
    $last = (Get-Item $profile).LastWriteTime
    if (((Get-Date) - $last).TotalMinutes -lt 10) { return $true }
  }
  $wins = Get-QqWindows | Where-Object { $_.Width -ge 800 -and $_.Height -ge 500 }
  return ($wins.Count -ge 1)
}

$docs = Join-Path $env:USERPROFILE 'Documents\Tencent Files'
try { New-Item -ItemType Directory -Force -Path $docs | Out-Null } catch {}

$exe = Ensure-OfficialQq
if (-not $exe) { Write-Error 'Official QQ.exe not available'; exit 2 }
Write-Log ('QQ_EXE=' + $exe)
Get-Process QQ -ErrorAction SilentlyContinue | Stop-Process -Force -Confirm:$false
Start-Sleep -Seconds 2
Start-Process -FilePath $exe -ArgumentList '--remote-debugging-port=9222'
Start-Sleep -Seconds 6
try {
  $cdp = Invoke-RestMethod 'http://127.0.0.1:9222/json' -TimeoutSec 5
  Write-Log ('CDP_TARGETS=' + @($cdp).Count)
  foreach ($t in @($cdp)) { Write-Log ('CDP_TARGET=' + $t.type + '|' + $t.url.Substring(0, [Math]::Min(140, $t.url.Length))) }
  $page = @($cdp) | Where-Object { $_.type -eq 'page' } | Select-Object -First 1
  if ($page -and $page.webSocketDebuggerUrl) {
    try {
      $ws = New-Object System.Net.WebSockets.ClientWebSocket
      $cts = New-Object System.Threading.CancellationTokenSource(5000)
      $ct = $cts.Token
      $ws.ConnectAsync([Uri]$page.webSocketDebuggerUrl, $ct).GetAwaiter().GetResult()
      $expr = "JSON.stringify([...document.querySelectorAll('input,button')].map(e=>({tag:e.tagName,type:e.type,ph:e.placeholder,id:e.id,cls:String(e.className).slice(0,60),txt:(e.innerText||'').slice(0,40)})))"
      $msg = @{ id=1; method='Runtime.evaluate'; params=@{ expression=$expr; returnByValue=$true } } | ConvertTo-Json -Depth 5 -Compress
      $bytes = [System.Text.Encoding]::UTF8.GetBytes($msg)
      $ws.SendAsync([ArraySegment[byte]]$bytes, [System.Net.WebSockets.WebSocketMessageType]::Text, $true, $ct).GetAwaiter().GetResult()
      $buf = New-Object byte[] 65536
      $sb = New-Object System.Text.StringBuilder
      do {
        $res = $ws.ReceiveAsync([ArraySegment[byte]]$buf, $ct).GetAwaiter().GetResult()
        [void]$sb.Append([System.Text.Encoding]::UTF8.GetString($buf, 0, $res.Count))
      } until ($res.EndOfMessage)
      $ws.Dispose()
      Write-Log ('CDP_DOM=' + $sb.ToString().Substring(0, [Math]::Min(1200, $sb.Length)))
    } catch { Write-Log ('CDP_EVAL_ERR=' + $_.Exception.Message) }
  }
} catch { Write-Log ('CDP_UNAVAILABLE=' + $_.Exception.Message) }

$accounts = @()
foreach ($i in 1..2) {
  $u = (Get-Item -Path "env:QQ_UIN_$i" -ErrorAction SilentlyContinue).Value
  $p = (Get-Item -Path "env:QQ_PASS_$i" -ErrorAction SilentlyContinue).Value
  if ($u -and $p) { $accounts += [PSCustomObject]@{ Index=$i; Uin=$u.Trim(); Pass=$p } }
}
if ($accounts.Count -eq 0) { Write-Error 'No QQ_UIN_*/QQ_PASS_* secrets configured'; exit 3 }

$results = New-Object System.Collections.Generic.List[Object]
$loginOkUin = ''

foreach ($acc in $accounts) {
  $rec = [PSCustomObject]@{
    index = $acc.Index
    uin = $acc.Uin
    status = 'NOT_ATTEMPTED'
    detail = ''
    screenshot = ''
    at = (Get-Date).ToString('o')
  }
  Write-Log ('TRY_UIN=' + $acc.Uin)
  # Bring QQ login window to foreground.
  for ($t = 0; $t -lt 8; $t++) {
    Dismiss-Dialogs
    $wins = Get-QqWindows | Sort-Object { [Math]::Abs($_.Width - 520) + [Math]::Abs($_.Height - 620) }
    if ($wins.Count -gt 0) { break }
    Start-Sleep -Seconds 3
  }
  if (-not $wins -or $wins.Count -eq 0) {
    $rec.status = 'NO_LOGIN_WINDOW'
    $rec.detail = 'Official QQ login window not detected on desktop'
    $rec.screenshot = Save-Shot ('qq_pw_u' + $acc.Index + '_nowin.png')
    $results.Add($rec)
    continue
  }
  $win = $wins[0]
  [void][QqPwWin]::ShowWindow($win.Handle, 9)
  [void][QqPwWin]::SetForegroundWindow($win.Handle)
  Start-Sleep -Milliseconds 500

  # Switch from QR login to account/password login (QQ NT label: 账密登录).
  $pwSwitch = $null
  for ($try = 0; $try -lt 4; $try++) {
    $pwSwitch = Find-UiaByName $win.Handle @('账密登录', '密码登录', '账号密码', 'Password')
    if ($pwSwitch) { break }
    Start-Sleep -Seconds 2
  }
  if ($pwSwitch) {
    [void](Invoke-UiaClick $pwSwitch)
    Write-Log ('UIA_SWITCH_CLICKED=' + $pwSwitch.Current.Name)
    Start-Sleep -Milliseconds 1500
  } else {
    Write-Log 'UIA_SWITCH_NOT_FOUND; coordinate click fallback'
    Click-Point ([int]($win.Rect.Left + 0.36 * $win.Width)) ([int]($win.Rect.Top + 0.762 * $win.Height))
    Start-Sleep -Milliseconds 1500
  }

  $w2 = $win.Width; $h2 = $win.Height
  $pxUin = [int]($win.Rect.Left + 0.36 * $w2); $pyUin = [int]($win.Rect.Top + 0.32 * $h2)
  $pxPass = [int]($win.Rect.Left + 0.36 * $w2); $pyPass = [int]($win.Rect.Top + 0.435 * $h2)
  $pxAgree = [int]($win.Rect.Left + 0.13 * $w2); $pyAgree = [int]($win.Rect.Top + 0.69 * $h2)
  $pxLogin = [int]($win.Rect.Left + 0.36 * $w2); $pyLogin = [int]($win.Rect.Top + 0.60 * $h2)

  $edits = Get-UiaByType $win.Handle 'Edit'
  $uiaUin = $null
  foreach ($e in $edits) {
    $n = ''
    try { $n = $e.Current.Name } catch {}
    if ($n -match 'QQ号|号码|账号|手机号|UIN|Username|输入') { $uiaUin = $e; break }
  }
  if (-not $uiaUin -and $edits.Count -ge 1) { $uiaUin = $edits[0] }
  Write-Log ('UIA_EDITS=' + $edits.Count + ' UIN=' + $(if ($uiaUin) { $uiaUin.Current.Name } else { 'NULL' }) + ' PASS_FIELD=custom_click')

  if ($uiaUin) {
    [void](Set-UiaValue $uiaUin $acc.Uin)
    [void](Fill-Password $win.Handle $acc.Pass $pxPass $pyPass)
    Start-Sleep -Milliseconds 300
    $agreed = $false
    foreach ($cb in (Get-UiaByType $win.Handle 'CheckBox')) {
      $cn = ''
      try { $cn = $cb.Current.Name } catch {}
      if ($cn -match '阅读|同意|协议') {
        try {
          $tp = $cb.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
          if ($tp.Current.ToggleState -ne [System.Windows.Automation.ToggleState]::On) {
            $tp.Toggle()
            $agreed = $true
            Write-Log ('UIA_AGREED=' + $cn)
          }
        } catch { [void](Invoke-UiaClick $cb); $agreed = $true }
      }
    }
    if (-not $agreed) { Click-Point $pxAgree $pyAgree; Write-Log 'AGREE_COORD_CLICK' }
    $btn = $null
    foreach ($b in (Get-UiaByType $win.Handle 'Button')) {
      try {
        if ($b.Current.Name -match '^登\s*录$') { $btn = $b; break }
      } catch {}
    }
    Save-Shot ('qq_pw_u' + $acc.Index + '_before_login.png') | Out-Null
    if ($btn) { [void](Invoke-UiaClick $btn); Write-Log ('UIA_LOGIN_CLICKED=' + $btn.Current.Name) }
    else { Click-Point $pxLogin $pyLogin; Write-Log 'LOGIN_COORD_CLICK' }
    Write-Log 'UIA_CREDENTIALS_SUBMITTED'
  } else {
    $rec.status = 'UIA_FIELDS_MISSING'
    $rec.detail = 'QQ login window did not expose editable account field'
    $rec.screenshot = Save-Shot ('qq_pw_u' + $acc.Index + '_fields.png')
    $results.Add($rec)
    continue
  }

  $verified = $false
  for ($w = 0; $w -lt 12; $w++) {
    Start-Sleep -Seconds 3
    if (Test-UinLoggedIn $acc.Uin) { $verified = $true; break }
    $cur = Get-QqWindows
    $verifyHit = $cur | Where-Object { $_.Title -match '验证|安全|滑块|设备|短信' }
    if ($verifyHit) {
      $rec.status = 'NEED_VERIFY'
      $rec.detail = ('Security verification window: ' + $verifyHit.Title)
      break
    }
  }
  $rec.screenshot = Save-Shot ('qq_pw_u' + $acc.Index + '_result.png')
  if ($verified) {
    $rec.status = 'LOGIN_OK'
    $rec.detail = 'Official QQ profile updated and main window detected'
    $loginOkUin = $acc.Uin
    break
  }
  if ($rec.status -eq 'NOT_ATTEMPTED') {
    $rec.status = 'LOGIN_UNVERIFIED'
    $rec.detail = 'Credentials submitted but no confirmed login state within 36s'
  }
  $results.Add($rec)
  # Do not attempt second account on same QQ client instance until first resolves.
  break
}

$report = [PSCustomObject]@{
  generated_at = (Get-Date).ToString('o')
  login_ok_uin = $loginOkUin
  accounts = @($results)
}
$reportPath = Join-Path $OutDir 'qq_password_login_report.json'
($report | ConvertTo-Json -Depth 5) | Set-Content -Path $reportPath -Encoding UTF8
Write-Log ('REPORT=' + $reportPath)
Write-Log ('LOGIN_OK_UIN=' + $loginOkUin)
if ($loginOkUin) { exit 0 } else { exit 10 }
