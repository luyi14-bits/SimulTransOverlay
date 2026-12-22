[CmdletBinding()]
param(
    [string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe'),
    [string]$OutputDirectory,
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
$version = Invoke-ProjectPython -c "import src; print(src.__version__)"
$name = if ($Offline) { 'SimulTransOverlay-Offline' } else { 'SimulTransOverlay' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $PSScriptRoot "dist\releases\v$version" }
$stage = Join-Path $PSScriptRoot 'build\windows-payload'
$bundle = Join-Path $OutputDirectory $name
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) { throw 'The Windows x64 .NET Framework 4 compiler is required.' }
if (Test-Path -LiteralPath $bundle) { throw 'Choose a fresh -OutputDirectory to preserve the previous package.' }
$flags = @(
    '--clean', '--noconfirm', '--onedir', '--windowed', '--noupx',
    '--name', $name, '--distpath', $stage, '--contents-directory', '.',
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
# Some embedded CPython distributions read a supplemental public certificate
# distrust list beside ssl.py. Preserve that runtime policy in frozen builds.
$denyList = Invoke-ProjectPython -c "import ssl, pathlib; print(pathlib.Path(ssl.__file__).with_name('codex-rejected-cas.pem'))"
if (Test-Path -LiteralPath $denyList -PathType Leaf) {
    $flags += @('--add-data', ($denyList + ':.'))
}
Invoke-ProjectPython -m PyInstaller @flags main.py
Invoke-ProjectPython scripts/stage_windows.py (Join-Path $stage $name) $bundle
$launcher = Join-Path $bundle 'SimulTransOverlay.exe'
$launcherSource = (Resolve-Path -LiteralPath 'scripts/WindowsLauncher.cs').Path
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /utf8output /codepage:65001 "/out:$launcher" $launcherSource
if ($LASTEXITCODE -ne 0) { throw 'Windows launcher compilation failed.' }
$packageOptions = @()
if ($Offline) {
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
Invoke-ProjectPython scripts/audit_windows_bundle.py $bundle
if (-not $SkipZip) {
    Invoke-ProjectPython scripts/package_release.py $bundle $version @packageOptions
}
Write-Host "Ready: $bundle\SimulTransOverlay.exe"
