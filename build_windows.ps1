param([string]$Python = "python")
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-CheckedPython {
    & $script:Executable @args
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE" }
}
$script:Executable = $Python
Invoke-CheckedPython -c "import sys,struct,tkinter; assert sys.platform=='win32' and struct.calcsize('P')==8 and sys.version_info>=(3,11)"
Invoke-CheckedPython -m venv .venv-win
$script:Executable = Join-Path $PSScriptRoot '.venv-win\Scripts\python.exe'
Invoke-CheckedPython -m pip install -r requirements-dev.txt
Invoke-CheckedPython -m pip check
Invoke-CheckedPython -m pytest -q --timeout=90
Invoke-CheckedPython main.py --smoke-test
Invoke-CheckedPython -m PyInstaller --clean --noconfirm privacyguard.spec
$exe = Join-Path $PSScriptRoot 'dist\PrivacyGuardHub.exe'
if (!(Test-Path -LiteralPath $exe -PathType Leaf)) { throw "Missing EXE" }
$p = Start-Process -FilePath $exe -ArgumentList '--smoke-test' -PassThru
if (!$p.WaitForExit(90000)) {
    $p.Kill()
    throw "GUI smoke test timeout"
}
if ($p.ExitCode -ne 0) { throw "GUI smoke test failed" }
& $script:Executable -m pip freeze | Out-File -Encoding ascii dist\versions.txt
$checksum = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
"$checksum  PrivacyGuardHub.exe" | Out-File -Encoding ascii dist\SHA256SUMS.txt
Write-Host "Created $exe"
