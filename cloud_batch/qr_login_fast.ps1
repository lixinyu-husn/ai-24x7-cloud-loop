# 云端 Windows 官方 QQ 快速出码（仅腾讯官方安装包，无第三方外挂）
# 与 qr_login_windows.ps1 同源同包；自动消解首次启动的"无法访问个人文件夹"弹窗，多轮截图并立即产出 artifact
param(
  [string]$OutDir = "$env:GITHUB_WORKSPACE\cloud_batch\qr"
)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class QrWin {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int max);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
  [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Dismiss-QQDialogs {
  # 关闭 QQ 首次启动弹窗（如"无法访问个人文件夹 ... 确认/取消"），按 Enter 等价于点击"确认"
  for ($round = 0; $round -lt 6; $round++) {
    $script:dlg = New-Object System.Collections.Generic.List[IntPtr]
    $cb = [QrWin+EnumWindowsProc]{
      param($h, $l)
      if ([QrWin]::IsWindowVisible($h)) {
        $sb = New-Object System.Text.StringBuilder 256
        [void][QrWin]::GetWindowText($h, $sb, 256)
        $t = $sb.ToString()
        $r = New-Object QrWin+RECT
        [void][QrWin]::GetWindowRect($h, [ref]$r)
        $w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top
        if (($t -eq 'QQ' -or $t -match '无法访问|个人文件夹|腾讯|确认|提示') -and $w -gt 100 -and $w -lt 620 -and $ht -gt 80 -and $ht -lt 400) {
          $script:dlg.Add($h)
        }
      }
      return $true
    }
    [void][QrWin]::EnumWindows($cb, [IntPtr]::Zero)
    if ($script:dlg.Count -eq 0) { return $true }
    foreach ($h in $script:dlg) {
      [void][QrWin]::SetForegroundWindow($h)
      Start-Sleep -Milliseconds 300
      [QrWin]::keybd_event(0x0D, 0, 0, [UIntPtr]::Zero)
      [QrWin]::keybd_event(0x0D, 0, 2, [UIntPtr]::Zero)
      Write-Host ('DIALOG_DISMISS=' + $h)
      Start-Sleep -Milliseconds 600
    }
  }
  return $false
}

function Save-Screen($name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
  $p = Join-Path $OutDir $name
  $bmp.Save($p, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  return $p
}

function Save-QQWindowCrop($name) {
  # 优先定位 QQ 登录窗口（可能是独立窗口而非主窗口）
  $qqPids = @(Get-Process QQ -ErrorAction SilentlyContinue | ForEach-Object { [uint32]$_.Id })
  $cands = New-Object System.Collections.Generic.List[Object]
  $cb = [QrWin+EnumWindowsProc]{
    param($h, $l)
    if ([QrWin]::IsWindowVisible($h)) {
      $pidOut = [uint32]0
      [void][QrWin]::GetWindowThreadProcessId($h, [ref]$pidOut)
      if ($qqPids -contains $pidOut) {
        $r = New-Object QrWin+RECT
        [void][QrWin]::GetWindowRect($h, [ref]$r)
        $w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top
        if ($w -ge 250 -and $ht -ge 350) {
          $sb = New-Object System.Text.StringBuilder 256
          [void][QrWin]::GetWindowText($h, $sb, 256)
          $score = 0
          if ($sb.ToString() -match '登录|扫码|安全') { $score += 100 }
          if ($w -le 900 -and $ht -le 900) { $score += 50 }
          $cands.Add([PSCustomObject]@{ Handle=$h; Rect=$r; Title=$sb.ToString(); Score=$score })
        }
      }
    }
    return $true
  }
  [void][QrWin]::EnumWindows($cb, [IntPtr]::Zero)
  $win = $cands | Sort-Object -Property Score -Descending | Select-Object -First 1
  $script:QR_WINDOW_TITLE = if ($win) { $win.Title } else { '' }
  if (-not $win) {
    $p = Get-Process QQ -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if (-not $p) { return Save-Screen $name }
    $r = New-Object QrWin+RECT
    [void][QrWin]::GetWindowRect($p.MainWindowHandle, [ref]$r)
    $w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
    if ($w -lt 200 -or $h -lt 200) { return Save-Screen $name }
    $win = [PSCustomObject]@{ Rect=$r; Title=$p.MainWindowTitle }
    $script:QR_WINDOW_TITLE = $win.Title
  }
  $r = $win.Rect
  $w = $r.Right - $r.Left; $h = $r.Bottom - $r.Top
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $x = [Math]::Max(0, $r.Left); $y = [Math]::Max(0, $r.Top)
  $cw = [Math]::Min($w, $b.Width - $x); $ch = [Math]::Min($h, $b.Height - $y)
  if ($cw -lt 200 -or $ch -lt 200) { return Save-Screen $name }
  $bmp = New-Object System.Drawing.Bitmap($cw, $ch)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen((New-Object System.Drawing.Point($x, $y)), [System.Drawing.Point]::Empty, (New-Object System.Drawing.Size($cw, $ch)))
  $out = Join-Path $OutDir $name
  $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  return $out
}

$docs = Join-Path $env:USERPROFILE 'Documents\Tencent Files'
try { New-Item -ItemType Directory -Force -Path $docs | Out-Null; Write-Host ('DOCS_READY=' + $docs) }
catch { Write-Host ('DOCS_MKDIR_SKIP ' + $_.Exception.Message) }

$exe = @('C:\Program Files\Tencent\QQNT\QQ.exe', 'C:\Program Files (x86)\Tencent\QQNT\QQ.exe') |
  Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) {
  $candidates = @()
  if ($env:QQ_SETUP_URL) { $candidates += $env:QQ_SETUP_URL }
  $cfgUrl = 'https://qq-web.cdn-go.cn/im.qq.com_new/latest/rainbow/pcConfig.json'
  $cfg = $null
  try { $cfg = Invoke-RestMethod -Uri $cfgUrl -UseBasicParsing } catch { Write-Host ('CFG_SKIP ' + $_.Exception.Message) }
  if ($cfg -and $cfg.Windows.ntDownloadX64Url) {
    $url = $cfg.Windows.ntDownloadX64Url
    $path = ([Uri]$url).AbsolutePath
    $candidates += @($url, ('https://dldir1.qq.com' + $path), ('https://dldir1v6.qq.com' + $path), ('https://qqdl.gtimg.cn' + $path))
  }
  $inst = Join-Path $env:RUNNER_TEMP 'qq_official.exe'
  $ok = $false
  $hdr = @{}
  if ($env:GITHUB_TOKEN) { $hdr['Authorization'] = 'Bearer ' + $env:GITHUB_TOKEN }
  foreach ($u in $candidates) {
    try {
      $isPrivateAsset = $env:QQ_SETUP_URL -and ($u -eq $env:QQ_SETUP_URL) -and ($u -match 'api\.github\.com')
      $isSetupUrl = $env:QQ_SETUP_URL -and ($u -eq $env:QQ_SETUP_URL)
      $reqHdr = if ($isPrivateAsset) { $hdr + @{'Accept' = 'application/octet-stream'} } else { @{} }
      if (-not $isPrivateAsset -and -not $isSetupUrl) {
        $r = Invoke-WebRequest -Uri $u -Method Head -UseBasicParsing -TimeoutSec 20
        $clRaw = @($r.Headers['Content-Length'])[0]
        $clNum = 0
        [void][int]::TryParse([string]$clRaw, [ref]$clNum)
        if (-not ([int]$r.StatusCode -eq 200 -and $clNum -gt 10000000)) { continue }
      }
      Write-Host ('OFFICIAL_QQ_URL=' + $u)
      if ($reqHdr.Count -gt 0) {
        Invoke-WebRequest -Uri $u -OutFile $inst -UseBasicParsing -Headers $reqHdr -TimeoutSec 600
      } else {
        Invoke-WebRequest -Uri $u -OutFile $inst -UseBasicParsing -TimeoutSec 600
      }
      if ((Get-Item $inst).Length -gt 100000000) { $ok = $true; break }
    } catch { Write-Host ('CDN_SKIP ' + $u + ' : ' + $_.Exception.Message) }
  }
  if (-not $ok) { Write-Error 'All official QQ CDN endpoints blocked from this runner'; exit 4 }
  Write-Host ('installer bytes=' + (Get-Item $inst).Length)
  Start-Process -FilePath $inst -ArgumentList '/S' -Wait
  $exe = @('C:\Program Files\Tencent\QQNT\QQ.exe', 'C:\Program Files (x86)\Tencent\QQNT\QQ.exe') |
    Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $exe) { Write-Error 'Official QQ.exe not found after install'; exit 2 }
Write-Host ('QQ_EXE=' + $exe)

$running = Get-Process QQ -ErrorAction SilentlyContinue
if (-not $running) { Start-Process -FilePath $exe }

$meta = @()
for ($t = 1; $t -le 5; $t++) {
  Start-Sleep -Seconds 12
  [void](Dismiss-QQDialogs)
  $lastFull = Save-Screen ('qq_cloud_qr_fast_t' + $t + '_full.png')
  $lastCrop = Save-QQWindowCrop ('qq_cloud_qr_fast_t' + $t + '.png')
  $fullLen = (Get-Item $lastFull).Length
  $cropLen = (Get-Item $lastCrop).Length
  Write-Host ('SHOT_T' + $t + ' FULL=' + $fullLen + ' CROP=' + $cropLen + ' TITLE=' + $script:QR_WINDOW_TITLE)
  $meta += [PSCustomObject]@{ round=$t; full_bytes=$fullLen; crop_bytes=$cropLen; window_title=$script:QR_WINDOW_TITLE; at=(Get-Date).ToString('o') }
  Copy-Item $lastFull (Join-Path $OutDir 'qq_cloud_qr_fast_full.png') -Force
  Copy-Item $lastCrop (Join-Path $OutDir 'qq_cloud_qr_fast.png') -Force
}
($meta | ConvertTo-Json -Depth 3) | Set-Content -Path (Join-Path $OutDir 'qr_meta.json') -Encoding UTF8
Write-Host ('QR_FAST_FULL=' + (Join-Path $OutDir 'qq_cloud_qr_fast_full.png'))
Write-Host ('QR_FAST_CROP=' + (Join-Path $OutDir 'qq_cloud_qr_fast.png'))
Write-Host ('QR_META=' + (Join-Path $OutDir 'qr_meta.json'))
