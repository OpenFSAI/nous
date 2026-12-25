# Nous launcher. First run: finds Python, installs what Nous needs, checks it, adds a desktop shortcut, starts Nous.
Set-Location $PSScriptRoot
Write-Host "Starting Nous..." -ForegroundColor Cyan

function Test-Py($exe, $pre) {
  try { $out = & $exe @pre -c "import sys;print(sys.version_info[0])" 2>$null; return ($out -eq "3") } catch { return $false }
}
$py = $null
foreach ($c in @(@("py",@("-3")), @("python3",@()), @("python",@()))) {
  if ((Get-Command $c[0] -ErrorAction SilentlyContinue) -and (Test-Py $c[0] $c[1])) { $py = $c; break }
}
if (-not $py) {
  $found = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python","C:\Program Files\Python*","C:\Python*" -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($found -and (Test-Py $found.FullName @())) { $py = @($found.FullName,@()) }
}
if (-not $py) {
  Write-Host "Python 3 was not found." -ForegroundColor Red
  Write-Host "Install it from https://www.python.org/downloads/ and TICK 'Add python.exe to PATH' on the first screen, then run this again."
  Read-Host "Press Enter to close"; exit 1
}
$exe = $py[0]; $pre = $py[1]
$real = (& $exe @pre -c "import sys;print(sys.executable)").Trim()
$pyw = Join-Path (Split-Path $real) "pythonw.exe"
if (-not (Test-Path $pyw)) { $pyw = $real }

$marker = Join-Path $PSScriptRoot ".installed-0.1"
if (-not (Test-Path $marker)) {
  Write-Host "First run: installing what Nous needs (about a minute)..." -ForegroundColor Yellow
  & $exe @pre -m pip install -r requirements.txt --quiet --disable-pip-version-check
  if ($LASTEXITCODE -ne 0) { Write-Host "Install failed. Send the red text above to Claude." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
  Write-Host "Running checks..."
  & $exe @pre selftest.py | Select-Object -Last 1
  if ($LASTEXITCODE -ne 0) { Write-Host "Checks failed. Send the text above to Claude." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
  & $exe @pre selftest_app.py | Select-Object -Last 1
  if ($LASTEXITCODE -ne 0) { Write-Host "App checks failed. Send the text above to Claude." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
  try {
    $desk = [Environment]::GetFolderPath("Desktop")
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut((Join-Path $desk "Nous.lnk"))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = '"' + (Join-Path $PSScriptRoot "nous_app.py") + '"'
    $lnk.WorkingDirectory = $PSScriptRoot
    $lnk.IconLocation = (Join-Path $PSScriptRoot "ui\nous.ico")
    $lnk.Save()
    Write-Host "Added a Nous shortcut to your desktop." -ForegroundColor Green
  } catch { Write-Host "Could not add the desktop shortcut (not a problem)." -ForegroundColor DarkGray }
  New-Item $marker -ItemType File -Force | Out-Null
}

& $exe @pre -c "import nous_app, anthropic, pyautogui, pynput" 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "Something Nous needs is missing. Delete the file .installed-0.1 and run this again." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
Start-Process -FilePath $pyw -ArgumentList ('"' + (Join-Path $PSScriptRoot "nous_app.py") + '"') -WorkingDirectory $PSScriptRoot
Write-Host "Nous is open. You can close this window." -ForegroundColor Green
Start-Sleep -Seconds 3
