param(
  [string]$Uin = '',
  [string]$Pass = '',
  [string]$OutDir = "$env:GITHUB_WORKSPACE\cloud_batch\qr"
)
$ErrorActionPreference = 'Continue'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing

Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class QqPwdWin {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder sb, int n);
  [DllImport("user32.dll", CharSet=CharSet.Auto)] public static extern int GetClassName(IntPtr h, StringBuilder sb, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern short VkKeyScan(char ch);
  [DllImport("user32.dll")] public static extern uint MapVirtualKey(uint code, uint mapType);
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint x, uint y, uint d, UIntPtr e);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@

function Get-QqLoginWindow {
  $qqPids = @(Get-Process QQ -ErrorAction SilentlyContinue | ForEach-Object { [uint32]$_.Id })
  $cands = New-Object System.Collections.Generic.List[Object]
  $cb = [QqPwdWin+EnumProc]{
    param($h, $l)
    if ([QqPwdWin]::IsWindowVisible($h)) {
      $pidOut = [uint32]0
      [void][QqPwdWin]::GetWindowThreadProcessId($h, [ref]$pidOut)
      if ($qqPids -contains $pidOut) {
        $r = New-Object QqPwdWin+RECT
        [void][QqPwdWin]::GetWindowRect($h, [ref]$r)
        $w = $r.Right - $r.Left; $hh = $r.Bottom - $r.Top
        if ($w -ge 250 -and $hh -ge 350) {
          $sb = New-Object System.Text.StringBuilder 256
          [void][QqPwdWin]::GetWindowText($h, $sb, 256)
          $cs = New-Object System.Text.StringBuilder 256
          [void][QqPwdWin]::GetClassName($h, $cs, 256)
          $score = 0
          if ($sb.ToString() -match '登录|扫码|安全|QQ') { $score += 100 }
          if ($w -le 900 -and $hh -le 900) { $score += 50 }
          if ($cs.ToString() -eq 'Chrome_WidgetWin_1') { $score += 20 }
          $cands.Add([PSCustomObject]@{ Handle=$h; Pid=$pidOut; Cls=$cs.ToString(); Title=$sb.ToString(); Rect=$r; Score=$score })
        }
      }
    }
    return $true
  }
  [void][QqPwdWin]::EnumWindows($cb, [IntPtr]::Zero)
  foreach ($c in ($cands | Sort-Object Score -Descending)) {
    Write-Host ("CAND h=" + $c.Handle + " pid=" + $c.Pid + " cls=" + $c.Cls + " title=" + $c.Title + " rect=" + $c.Rect.Left + "," + $c.Rect.Top + "," + ($c.Rect.Right - $c.Rect.Left) + "," + ($c.Rect.Bottom - $c.Rect.Top))
  }
  $best = $cands | Sort-Object Score -Descending | Select-Object -First 1
  if ($best) { return [IntPtr]$best.Handle }
  return [IntPtr]::Zero
}

function Click-Rel([IntPtr]$h, [double]$rx, [double]$ry) {
  $r = New-Object QqPwdWin+RECT
  [void][QqPwdWin]::GetWindowRect($h, [ref]$r)
  $x = [int]($r.Left + ($r.Right - $r.Left) * $rx)
  $y = [int]($r.Top + ($r.Bottom - $r.Top) * $ry)
  [void][QqPwdWin]::SetCursorPos($x, $y)
  Start-Sleep -Milliseconds 120
  [QqPwdWin]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
  [QqPwdWin]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
  Write-Output ("CLICK_REL=" + $rx + "," + $ry + " ABS=" + $x + "," + $y)
}

function Shot-Win([IntPtr]$h, [string]$path) {
  $r = New-Object QqPwdWin+RECT
  [void][QqPwdWin]::GetWindowRect($h, [ref]$r)
  $w = $r.Right - $r.Left; $hh = $r.Bottom - $r.Top
  $bmp = New-Object System.Drawing.Bitmap $w, $hh
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($r.Left, $r.Top, 0, 0, (New-Object System.Drawing.Size $w, $hh))
  $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
  Write-Output ("SHOT=" + $path + " BYTES=" + (Get-Item $path).Length)
}

function Snap($u) {
  $db = "$env:APPDATA\QQ\Partitions\qqnt_$u\IndexedDB\app_._0.indexeddb.leveldb\000003.log"
  if (-not (Test-Path $db)) { return 'MISSING' }
  $fi = Get-Item $db
  $h = (Get-FileHash -Algorithm SHA256 $db).Hash.Substring(0, 16)
  return ($fi.Length.ToString() + '|' + $fi.LastWriteTimeUtc.Ticks.ToString() + '|' + $h)
}

function Get-UiaNodes {
  $root = [System.Windows.Automation.AutomationElement]::RootElement
  $wc = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ClassNameProperty, 'Chrome_WidgetWin_1')
  $nodes = @()
  foreach ($w in $root.FindAll([System.Windows.Automation.TreeScope]::Children, $wc)) {
    try {
      $all = $w.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      foreach ($e in $all) { try { $nodes += $e } catch {} }
    } catch {}
  }
  return $nodes
}

$dbpath = "$env:APPDATA\QQ\Partitions\qqnt_$Uin\IndexedDB\app_._0.indexeddb.leveldb\000003.log"
$before = Snap $Uin
Write-Output ("BEFORE uin=$Uin " + $before)

# 消解首次启动的"无法访问个人文件夹"等弹窗
$qqPids0 = @(Get-Process QQ -ErrorAction SilentlyContinue | ForEach-Object { [uint32]$_.Id })
$dlgs = New-Object System.Collections.Generic.List[IntPtr]
$dcb = [QqPwdWin+EnumProc]{
  param($h, $l)
  if ([QqPwdWin]::IsWindowVisible($h)) {
    $pidOut = [uint32]0
    [void][QqPwdWin]::GetWindowThreadProcessId($h, [ref]$pidOut)
    if ($qqPids0 -contains $pidOut) {
      $sb = New-Object System.Text.StringBuilder 256
      [void][QqPwdWin]::GetWindowText($h, $sb, 256)
      $r = New-Object QqPwdWin+RECT
      [void][QqPwdWin]::GetWindowRect($h, [ref]$r)
      $w = $r.Right - $r.Left; $hh = $r.Bottom - $r.Top
      if ($w -gt 100 -and $w -lt 620 -and $hh -gt 80 -and $hh -lt 400 -and $sb.ToString() -match 'QQ|无法访问|个人文件夹|确认|提示|腾讯') {
        $dlgs.Add($h)
      }
    }
  }
  return $true
}
[void][QqPwdWin]::EnumWindows($dcb, [IntPtr]::Zero)
foreach ($dh in $dlgs) {
  [void][QqPwdWin]::SetForegroundWindow($dh)
  Start-Sleep -Milliseconds 250
  [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
  Write-Output ("DIALOG_DISMISS=" + $dh)
  Start-Sleep -Milliseconds 500
}

$h = Get-QqLoginWindow
Write-Output ("LOGIN_HWND=" + $h)
if ($h -eq [IntPtr]::Zero) { Write-Output 'CLOUD_PWD_LOGIN=NO_WINDOW'; exit 2 }
[void][QqPwdWin]::ShowWindow($h, 9)
[void][QqPwdWin]::SetForegroundWindow($h)
Start-Sleep -Milliseconds 600
Shot-Win $h "$OutDir\pwd_qr_page.png"

# 切 QR -> 密码登录
Click-Rel $h 0.40 0.923
Start-Sleep -Seconds 2
[void][QqPwdWin]::SetForegroundWindow($h)
Shot-Win $h "$OutDir\pwd_page.png"

$nodes = Get-UiaNodes
Write-Output ("UIA_NODES=" + $nodes.Count)
$edits = @(); $btns = @(); $boxes = @()
foreach ($e in $nodes) {
  try {
    $c = $e.Current.ClassName; $t = $e.Current.ControlType.ProgrammaticName
    if ($c -match 'q-input__inner') { $edits += $e }
    if ($c -match 'login-btn') { $btns += $e }
    if ($t -eq 'ControlType.CheckBox' -and $c -match 'q-checkbox') { $boxes += $e }
  } catch {}
}
Write-Output ("UIA edits=" + $edits.Count + " btns=" + $btns.Count + " boxes=" + $boxes.Count)

if ($edits.Count -ge 2 -and $Uin -and $Pass) {
  # UIA 路径：账号框 -> TAB -> 密码框
  try {
    $edits[0].SetFocus()
    Start-Sleep -Milliseconds 150
    [System.Windows.Forms.SendKeys]::SendWait('^a')
    [System.Windows.Forms.SendKeys]::SendWait($Uin)
    Start-Sleep -Milliseconds 300
    $edits[1].SetFocus()
    Start-Sleep -Milliseconds 150
    [System.Windows.Forms.SendKeys]::SendWait('^a')
    [System.Windows.Forms.SendKeys]::SendWait($Pass)
    Write-Output 'UIA_TYPED=1'
  } catch { Write-Output ('UIA_TYPED_ERR=' + $_.Exception.Message) }
  if ($boxes.Count -ge 1) {
    try {
      $ag = $boxes | Sort-Object { $_.Current.BoundingRectangle.Y } | Select-Object -Last 1
      $tp = $ag.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
      if ($tp.Current.ToggleState -ne [System.Windows.Automation.ToggleState]::On) { $tp.Toggle(); Write-Output 'AGREED=1' }
    } catch {}
  }
  if ($btns.Count -ge 1) {
    try { $btns[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); Write-Output 'UIA_LOGIN_INVOKED=1' } catch {}
  }
} elseif ($Uin -and $Pass) {
  # 坐标路径：QQNT 标准账密页
  Click-Rel $h 0.50 0.36
  Start-Sleep -Milliseconds 150
  [System.Windows.Forms.SendKeys]::SendWait('^a')
  [System.Windows.Forms.SendKeys]::SendWait($Uin)
  Start-Sleep -Milliseconds 250
  # 真实扫描码输入密码（规避 SendKeys Unicode 被安全控件忽略）
  Click-Rel $h 0.50 0.49
  Start-Sleep -Milliseconds 250
  Write-Output ("PWD_LEN=" + $Pass.Length)
  foreach ($c in $Pass.ToCharArray()) {
    $v = [QqPwdWin]::VkKeyScan($c)
    $vk = [byte]($v -band 0xFF)
    $sh = (($v -shr 8) -band 1) -ne 0
    if ($sh) { [QqPwdWin]::keybd_event(0x10, 0, 0, [UIntPtr]::Zero) }
    $scan = [byte][QqPwdWin]::MapVirtualKey([uint32]$vk, 0)
    [QqPwdWin]::keybd_event($vk, $scan, 0, [UIntPtr]::Zero)
    [QqPwdWin]::keybd_event($vk, $scan, 2, [UIntPtr]::Zero)
    if ($sh) { [QqPwdWin]::keybd_event(0x10, 0, 2, [UIntPtr]::Zero) }
    Start-Sleep -Milliseconds 25
  }
  Start-Sleep -Milliseconds 300
  Shot-Win $h "$OutDir\pwd_filled.png"
  Click-Rel $h 0.14 0.80
  Start-Sleep -Milliseconds 200
  Click-Rel $h 0.50 0.707
  Write-Output 'COORD_LOGIN_CLICKED=1'
  Start-Sleep -Seconds 8
  Shot-Win $h "$OutDir\pwd_captcha.png"
  # 点选安全验证码中的两辆吉普车并确定（若本轮出现安全验证）
  Click-Rel $h 0.288 0.652
  Start-Sleep -Milliseconds 300
  Click-Rel $h 0.813 0.652
  Start-Sleep -Milliseconds 300
  Click-Rel $h 0.550 0.761
  Write-Output 'CAPTCHA_CLICKED=1'
}
Start-Sleep -Seconds 22
Shot-Win $h "$OutDir\pwd_after.png"
$after = Snap $Uin
$changed = ($after -ne $before)
Write-Output ("AFTER uin=$Uin " + $after + " changed=" + $changed)
if ($changed) { Write-Output ('LOGIN_OK_UIN=' + $Uin); Write-Output 'CLOUD_PWD_LOGIN=OK' }
else { Write-Output 'LOGIN_OK_UIN=NONE'; Write-Output 'CLOUD_PWD_LOGIN=FAIL' }
