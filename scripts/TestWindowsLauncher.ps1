# Test the production launcher and a separate test assembly with a disposable
# directory of versioned fixtures. Neither installation nor real DLL loading is needed.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'WindowsLauncher.cs')).Path
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$tempBase = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
$leaf = 'SimulTransLauncher-' + [guid]::NewGuid().ToString('N')
$temp = Join-Path $tempBase $leaf
$app = Join-Path $temp 'test app'
$work = Join-Path $temp 'working directory'
$fixtures = Join-Path $app 'fixtures'
$internal = Join-Path $app '_internal'
$utf8 = New-Object Text.UTF8Encoding($false)

function Build-TestExecutable([string]$OutputFile, [string[]]$Inputs) {
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ /utf8output /codepage:65001 "/out:$OutputFile" @Inputs
    if ($LASTEXITCODE -ne 0) { throw "Compilation failed for $OutputFile" }
}

function Invoke-LauncherProbe([string]$Exe, [string]$Options, [int]$Expected) {
    $process = Start-Process -WindowStyle Hidden -FilePath $Exe -ArgumentList $Options -WorkingDirectory $work -PassThru
    if (-not $process.WaitForExit(15000)) {
        $process.Kill()
        throw "Launcher timed out for $Options"
    }
    if ($process.ExitCode -ne $Expected) { throw "Exit $($process.ExitCode) for $Options, expected $Expected" }
}

function Read-LauncherReport([string]$Name) {
    $bytes = [IO.File]::ReadAllBytes((Join-Path $work $Name))
    if ($bytes[0] -ne 123) { throw "Unexpected JSON encoding in $Name" }
    return ($utf8.GetString($bytes) | ConvertFrom-Json)
}

try {
    $null = New-Item -ItemType Directory -Path $temp
    foreach ($folder in @($app, $work, $fixtures, $internal)) {
        $null = New-Item -ItemType Directory -Path $folder
    }
    $exe = Join-Path $app 'SimulTransOverlay.exe'
    Build-TestExecutable $exe @($source)
    $names = 'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'vcomp140.dll'
    $versions = foreach ($name in $names) {
        $file = Join-Path ([Environment]::SystemDirectory) $name
        if (Test-Path -LiteralPath $file -PathType Leaf) {
            $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($file)
            [Version]::new($info.FileMajorPart, $info.FileMinorPart, $info.FileBuildPart, $info.FilePrivatePart)
        }
    }
    $minimum = if (@($versions).Count -eq $names.Count) { $versions | Sort-Object | Select-Object -First 1 }
    $sourceText = [IO.File]::ReadAllText($source)
    if ($sourceText -notmatch 'Required = new Version\(([\d, ]+)\)') { throw 'Could not find version threshold' }
    $required = [version](($Matches[1] -replace ' ', '') -replace ',', '.')
    $expected = if ($minimum -and $minimum -ge $required) { 0 } else { 2 }
    Invoke-LauncherProbe $exe '--check-runtime --report "actual version.json"' $expected
    $actual = Read-LauncherReport 'actual version.json'
    if ($actual.ok -ne ($expected -eq 0) -or [string]$actual.detected_runtime -ne [string]$minimum -or
        $actual.required_runtime -ne $required.ToString()) { throw 'Incorrect system runtime report' }
    Write-Host "System minimum $minimum, required $required, exit $expected"

    # Compile separate test entry points alongside the original source. There is
    # no test flag, registry change, or version override in the production program.
    $fixtureSource = Join-Path $temp 'Fixture.cs'
    $fixture = @'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
[assembly: AssemblyFileVersion("VERSION_HERE")]
class Harness {
    static readonly string[] Cases = { "--input", "a b.wav", @"trailing\", "", "a\"b", "x\\\"y",
                                       "\u8bed\u97f3 \u6837\u672c", "&&", "%TEMP%", "--report", "a b.json" };
    public static int Main(string[] args) {
        string fixtures = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "fixtures");
        return WindowsLauncher.Run(args[0] == "forward" ? Cases : args, fixtures);
    }
    public static int Core(string[] args) {
        File.WriteAllText("child-started.txt", "ok");
        return File.Exists("cwd-marker.txt") && args.SequenceEqual(Cases) ? 37 : 39;
    }
}
class Child {
    public static int Main(string[] args) { return Harness.Core(args); }
}
'@
    $harness = Join-Path $app 'Harness.exe'
    $child = Join-Path $internal 'SimulTransOverlay.exe'
    [IO.File]::WriteAllText($fixtureSource, $fixture.Replace('VERSION_HERE', $required.ToString()), $utf8)
    Build-TestExecutable $harness @('/main:Harness', $source, $fixtureSource)
    [IO.File]::WriteAllText($fixtureSource, $fixture.Replace('VERSION_HERE', '14.0.0.0'), $utf8)
    Build-TestExecutable $child @('/main:Child', $source, $fixtureSource)
    Invoke-LauncherProbe $harness '--input missing.wav --report=missing.json' 2
    $missing = Read-LauncherReport 'missing.json'
    if ($missing.ok -or $null -ne $missing.detected_runtime -or -not $missing.error) { throw 'Missing DLL not detected' }
    foreach ($name in $names) { Copy-Item -LiteralPath $harness -Destination (Join-Path $fixtures $name) }
    Copy-Item -LiteralPath $child -Destination (Join-Path $fixtures 'vcomp140.dll') -Force
    Invoke-LauncherProbe $harness '--prepare en --report "nested\old.json"' 2
    $old = Read-LauncherReport 'nested\old.json'
    if ($old.ok -or $old.detected_runtime -ne '14.0.0.0') { throw 'Mixed runtime versions not detected' }
    Copy-Item -LiteralPath $harness -Destination (Join-Path $fixtures 'vcomp140.dll') -Force
    Invoke-LauncherProbe $harness '--check-runtime --report equal.json' 0
    $equal = Read-LauncherReport 'equal.json'
    if (-not $equal.ok -or $equal.detected_runtime -ne $required.ToString()) { throw 'Minimum version rejected' }
    $newer = Join-Path $temp 'newer.exe'
    [IO.File]::WriteAllText($fixtureSource, $fixture.Replace('VERSION_HERE', '14.99.60000.0'), $utf8)
    Build-TestExecutable $newer @('/main:Child', $source, $fixtureSource)
    foreach ($name in $names) { Copy-Item -LiteralPath $newer -Destination (Join-Path $fixtures $name) -Force }
    Invoke-LauncherProbe $harness '--check-runtime --report newer.json' 0
    $above = Read-LauncherReport 'newer.json'
    if (-not $above.ok -or $above.detected_runtime -ne '14.99.60000.0') { throw 'Newer version rejected' }
    if (Test-Path -LiteralPath (Join-Path $work 'child-started.txt')) { throw 'Unexpected launch of native core' }
    [IO.File]::WriteAllText((Join-Path $work 'cwd-marker.txt'), 'ok')
    Invoke-LauncherProbe $harness 'forward' 37
    if (-not (Test-Path -LiteralPath (Join-Path $work 'child-started.txt'))) { throw 'Child did not inherit working directory' }
    Write-Host 'PASS: native versions, missing DLLs, mixed versions, minimum and newer versions, report, argv, cwd, child exit code.'
}
finally {
    if (Test-Path -LiteralPath $temp -PathType Container) {
        $resolved = (Resolve-Path -LiteralPath $temp).Path
        if ($resolved -eq $temp -and [IO.Path]::GetDirectoryName($resolved) -eq $tempBase -and
            [IO.Path]::GetFileName($resolved) -eq $leaf -and $leaf -match '^SimulTransLauncher-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
}
