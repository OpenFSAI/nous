# Nous launcher: finds Python, installs requirements, asks for your key (hidden, this window only), runs checks, then your task.
Set-Location $PSScriptRoot
Write-Host "Nous launcher" -ForegroundColor Cyan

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
Write-Host "Using Python: $exe" -ForegroundColor DarkGray

& $exe @pre -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "Install failed. Send the red text above to Claude." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }

if (-not $env:ANTHROPIC_API_KEY) {
  $s = Read-Host "Paste your Anthropic API key (hidden, never saved)" -AsSecureString
  $env:ANTHROPIC_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
Write-Host "Running self-tests..."
& $exe @pre selftest.py
if ($LASTEXITCODE -ne 0) { Write-Host "Self-tests failed. Send the text above to Claude." -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }
if (-not (Test-Path nous_settings.json)) { & $exe @pre nous.py --setup }
if (-not $env:NOUS_MODEL) { $env:NOUS_MODEL = "claude-sonnet-5-5" }  # cheaper model for testing; set NOUS_MODEL=claude-fable-5-2 for the best one
Write-Host "Model: $env:NOUS_MODEL" -ForegroundColor DarkGray
while ($true) {
  $task = Read-Host "`nWhat should Nous do? (Enter to quit)"
  if (-not $task) { break }
  Write-Host "Stop any time: Ctrl+Alt+Q or move the mouse into a screen corner." -ForegroundColor Yellow
  $env:NOUS_TASK = $task
  & $exe @pre nous.py "task-from-env"
  Remove-Item Env:NOUS_TASK
}
