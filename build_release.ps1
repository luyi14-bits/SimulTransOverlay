[CmdletBinding()]
param(
    [string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    [switch]$SkipZip
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
function Invoke-ProjectPython {
    & $Python @args
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE" }
}
Invoke-ProjectPython -m pip check
$qt = Invoke-ProjectPython -c "import pathlib, PySide6; print(pathlib.Path(PySide6.__file__).parent)"
$version = Invoke-ProjectPython -c "import src; print(src.__version__)"
$bundle = Join-Path $PSScriptRoot 'dist\SimulTransOverlay'
$flags = @(
    '--clean', '--noconfirm', '--onedir', '--windowed', '--noupx',
    '--name', 'SimulTransOverlay',
    '--add-data', 'src/asr_models.json:src',
    '--collect-data', 'faster_whisper',
    '--collect-binaries', 'ctranslate2',
    '--collect-binaries', 'onnxruntime',
    '--collect-all', 'pyaudiowpatch',
    '--exclude-module', 'torch', '--exclude-module', 'torchaudio',
    '--exclude-module', 'transformers', '--exclude-module', 'tensorflow',
    '--exclude-module', 'onnxruntime.quantization', '--exclude-module', 'onnxruntime.transformers',
    '--exclude-module', 'funasr', '--exclude-module', 'pytest'
)
foreach ($dll in 'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll', 'vcruntime140.dll', 'vcruntime140_1.dll') {
    $flags += @('--add-binary', ((Join-Path $qt $dll) + ':.'))
}
# Some embedded CPython distributions read a supplemental public certificate
# distrust list beside ssl.py. Preserve that runtime policy in frozen builds.
$denyList = Invoke-ProjectPython -c "import ssl, pathlib; print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if (Test-Path -LiteralPath $denyList -PathType Leaf) {
    $flags += @('--add-data', ($denyList + ':.'))
}
Invoke-ProjectPython -m PyInstaller @flags main.py
Copy-Item -LiteralPath 'LICENSE','README.md','THIRD-PARTY-LICENSES.md' -Destination $bundle
Invoke-ProjectPython scripts/collect_notices.py (Join-Path $bundle 'third-party')
if (-not $SkipZip) {
    Invoke-ProjectPython scripts/package_release.py $bundle $version
}
Write-Host "Ready: $bundle\SimulTransOverlay.exe"
