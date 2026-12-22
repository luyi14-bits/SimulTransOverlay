[CmdletBinding()]
param(
    [string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    [switch]$SkipZip,
    [switch]$Offline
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
$name = if ($Offline) { 'SimulTransOverlay-Offline' } else { 'SimulTransOverlay' }
$bundle = Join-Path $PSScriptRoot "dist\$name"
$flags = @(
    '--clean', '--noconfirm', '--onedir', '--windowed', '--noupx',
    '--name', $name,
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
if ($Offline) {
    $flags += @('--runtime-hook', (Join-Path $PSScriptRoot 'scripts\offline_runtime.py'))
}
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
$packageOptions = @()
if ($Offline) {
    Rename-Item -LiteralPath (Join-Path $bundle "$name.exe") -NewName 'SimulTransOverlay.exe'
    Invoke-ProjectPython scripts/bundle_models.py $bundle
    Copy-Item -LiteralPath 'docs/OFFLINE.md' -Destination (Join-Path $bundle 'README.md')
    $packageOptions += '--offline'
} else {
    Copy-Item -LiteralPath 'README.md' -Destination $bundle
}
Copy-Item -LiteralPath 'LICENSE','THIRD-PARTY-LICENSES.md' -Destination $bundle
Invoke-ProjectPython scripts/collect_notices.py (Join-Path $bundle 'third-party')
Copy-Item -LiteralPath 'scripts/third_party_notices/silero-vad-MIT.txt','docs/RELEASE-SOURCES.md' -Destination (Join-Path $bundle 'third-party')
Copy-Item -LiteralPath 'scripts/third_party_notices/runtime-notices' -Destination (Join-Path $bundle 'third-party') -Recurse
if ($Offline) {
    Copy-Item -LiteralPath 'scripts/third_party_notices/whisper-MIT.txt' -Destination (Join-Path $bundle 'third-party')
}
if (-not $SkipZip) {
    Invoke-ProjectPython scripts/package_release.py $bundle $version @packageOptions
}
Write-Host "Ready: $bundle\SimulTransOverlay.exe"
