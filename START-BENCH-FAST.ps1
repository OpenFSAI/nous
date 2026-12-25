# Nous launcher: finds Python, installs requirements, asks for your key (hidden, this window only), runs checks, then your task.
Set-Location $PSScriptRoot
Write-Host "Nous benchmark (Fast model)" -ForegroundColor Cyan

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
Write-Host "Benchmark: 4 tasks x 5 runs on the Fast model (Haiku 5.5), each run stops at an estimated 25 cents (20 runs, usually under a dollar in total). Do not touch the mouse or keyboard until it finishes (about 30-60 min)." -ForegroundColor Yellow
Read-Host "Close other windows with private info, then press Enter to start"
& $exe @pre -u bench.py --task all --runs 5 --model claude-haiku-5-5 --max-cost 0.25 2>&1 | Tee-Object -FilePath nous-bench-log.txt
Write-Host "Done. Results are in the newest folder inside bench_results, and in nous-bench-log.txt. Send Claude the last 30 lines of this window." -ForegroundColor Green
Read-Host "Press Enter to close"
