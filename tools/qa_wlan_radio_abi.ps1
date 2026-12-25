# Isolated hosted-Windows compile-only QA. Never builds or executes a WLAN client.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_OS -cne 'Windows' -or
    $env:RUNNER_ARCH -cne 'X64' -or [IntPtr]::Size -ne 8 -or
    [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne
        [System.Runtime.InteropServices.Architecture]::X64 -or
    [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne
        [System.Runtime.InteropServices.Architecture]::X64) {
    throw 'Expected authorized hosted Windows x64 runner'
}
if ($env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z') {
    throw 'Expected exact GitHub checkout identity'
}

function Get-SafePath([string]$Value) {
    # Paths are fixed installed-tool or runner paths, not event text. Reject CMD
    # expansion/control characters before they can enter the fixed batch invocation.
    if ([string]::IsNullOrWhiteSpace($Value) -or
        -not [IO.Path]::IsPathFullyQualified($Value) -or
        $Value -match '[%!"\r\n^&|<>]') {
        throw 'Unexpected absolute path'
    }
    $full = [IO.Path]::GetFullPath($Value)
    if ($full -match '[%!"\r\n^&|<>]') { throw 'Unexpected canonical path' }
    return $full
}
function Require-PlainFile([string]$Path) {
    $full = Get-SafePath $Path
    $item = Get-Item -LiteralPath $full -ErrorAction Stop
    if ($item.PSIsContainer -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        -not [string]::Equals($item.FullName,$full,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Unexpected file at required pinned path'
    }
    return $item.FullName
}
function Require-PlainDirectory([string]$Path) {
    $full = Get-SafePath $Path
    $item = Get-Item -LiteralPath $full -ErrorAction Stop
    if (-not $item.PSIsContainer -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        -not [string]::Equals($item.FullName,$full,[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Unexpected required directory'
    }
    return $item.FullName
}
function Print-Digest([string]$Name,[string]$Path) {
    $digest = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    Write-Host "$Name=$Path SHA256=$digest"
}

$workspace = Require-PlainDirectory $env:GITHUB_WORKSPACE
$tools = Require-PlainDirectory (Join-Path $workspace 'tools')
if (-not [string]::Equals($tools,(Get-SafePath $PSScriptRoot),[StringComparison]::OrdinalIgnoreCase)) {
    throw 'ABI gate must run from the checked-out tools directory'
}
$source = Require-PlainFile (Join-Path $tools 'qa_wlan_radio_abi.cpp')
$script = Require-PlainFile $PSCommandPath
$runnerTemp = Require-PlainDirectory $env:RUNNER_TEMP
$programFiles = Require-PlainDirectory $env:ProgramFiles
$programFiles86 = Require-PlainDirectory ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)'))
$systemRoot = Require-PlainDirectory $env:SystemRoot
$cmd = Require-PlainFile (Join-Path $systemRoot 'System32\cmd.exe')

# Exact installed versions, not floating discovery or PATH search. Missing any
# component means the ABI gate fails; no installer, download, or fallback.
$vs = Require-PlainDirectory (Join-Path $programFiles 'Microsoft Visual Studio\18\Enterprise')
$vcvars = Require-PlainFile (Join-Path $vs 'VC\Auxiliary\Build\vcvarsall.bat')
$vc = Require-PlainDirectory (Join-Path $vs 'VC\Tools\MSVC\14.44.35207')
$cl = Require-PlainFile (Join-Path $vc 'bin\Hostx64\x64\cl.exe')
$vcInclude = Require-PlainDirectory (Join-Path $vc 'include')
$sdk = Require-PlainDirectory (Join-Path $programFiles86 'Windows Kits\10\Include\10.0.26100.0')
$sdkUm = Require-PlainDirectory (Join-Path $sdk 'um')
$sdkShared = Require-PlainDirectory (Join-Path $sdk 'shared')
$sdkUcrt = Require-PlainDirectory (Join-Path $sdk 'ucrt')
$windowsHeader = Require-PlainFile (Join-Path $sdkUm 'Windows.h')
$wlanHeader = Require-PlainFile (Join-Path $sdkUm 'wlanapi.h')
$dot11Header = Require-PlainFile (Join-Path $sdkShared 'windot11.h')

$version = (Get-Item -LiteralPath $cl).VersionInfo
if ($version.FileMajorPart -ne 19 -or $version.FileMinorPart -ne 44) {
    throw 'Unexpected compiler file version'
}
Write-Host "WLAN_ABI_CHECKOUT=$env:GITHUB_SHA"
Write-Host 'WLAN_ABI_TARGET=x64 SDK=10.0.26100.0 MSVC_TOOLSET=14.44.35207'
Write-Host "WLAN_ABI_COMPILER_FILE_VERSION=$($version.FileVersion)"
Print-Digest 'WLAN_ABI_CL' $cl
Print-Digest 'WLAN_ABI_VCVARS' $vcvars
Print-Digest 'WLAN_ABI_WINDOWS_HEADER' $windowsHeader
Print-Digest 'WLAN_ABI_WLAN_HEADER' $wlanHeader
Print-Digest 'WLAN_ABI_DOT11_HEADER' $dot11Header
Print-Digest 'WLAN_ABI_SOURCE' $source
Print-Digest 'WLAN_ABI_SCRIPT' $script

$temp = Get-SafePath (Join-Path $runnerTemp ("lanpulse-wlan-abi-" + [Guid]::NewGuid().ToString('N')))
if (Test-Path -LiteralPath $temp) { throw 'Temporary directory already exists' }
$null = New-Item -ItemType Directory -Path $temp
$batch = Join-Path $temp 'compile-only.cmd'
$object = Join-Path $temp 'wlan-radio-abi.obj'
$stdout = Join-Path $temp 'stdout.txt'
$stderr = Join-Path $temp 'stderr.txt'
$passed = $false
try {
    # Fixed batch text; only prevalidated local file/directory paths enter its environment.
    # /X ignores ambient INCLUDE; the only include search roots are selected SDK/VC.
    # /c compiles an object without linking, and CL/_CL_ cannot append ambient options.
    $batchText = @'
@echo off
setlocal DisableDelayedExpansion
call "%LP_ABI_VCVARS%" x64 10.0.26100.0 -vcvars_ver=14.44.35207
if errorlevel 1 exit /b 21
if /I not "%VSCMD_ARG_HOST_ARCH%"=="x64" exit /b 22
if /I not "%VSCMD_ARG_TGT_ARCH%"=="x64" exit /b 23
if /I not "%WindowsSDKVersion%"=="10.0.26100.0\" if /I not "%WindowsSDKVersion%"=="10.0.26100.0" exit /b 24
if /I not "%VCToolsVersion%"=="14.44.35207\" if /I not "%VCToolsVersion%"=="14.44.35207" exit /b 25
echo WLAN_ABI_VCVARS_TARGET_HOST=%VSCMD_ARG_TGT_ARCH%/%VSCMD_ARG_HOST_ARCH%
echo WLAN_ABI_VCVARS_SDK=%WindowsSDKVersion%
echo WLAN_ABI_VCVARS_TOOLSET=%VCToolsVersion%
set "CL="
set "_CL_="
"%LP_ABI_CL%" /nologo /Bv /c /std:c++17 /W4 /WX /showIncludes /X /D_WIN32_WINNT=0x0A00 /DWINVER=0x0A00 /I "%LP_ABI_VCINC%" /I "%LP_ABI_SDKUCRT%" /I "%LP_ABI_SDKSHARED%" /I "%LP_ABI_SDKUM%" /Fo"%LP_ABI_OBJ%" "%LP_ABI_SRC%"
exit /b %ERRORLEVEL%
'@
    [IO.File]::WriteAllText($batch,($batchText -replace '\r?\n',[Environment]::NewLine),[Text.Encoding]::ASCII)
    $childEnv = @{
        LP_ABI_BATCH=$batch; LP_ABI_VCVARS=$vcvars; LP_ABI_CL=$cl
        LP_ABI_VCINC=$vcInclude; LP_ABI_SDKUCRT=$sdkUcrt
        LP_ABI_SDKSHARED=$sdkShared; LP_ABI_SDKUM=$sdkUm
        LP_ABI_OBJ=$object; LP_ABI_SRC=$source
    }
    $processArgs = @{
        FilePath=$cmd; ArgumentList=@('/d','/s','/c','call "%LP_ABI_BATCH%"')
        Environment=$childEnv; WorkingDirectory=$temp; RedirectStandardOutput=$stdout
        RedirectStandardError=$stderr; Wait=$true; PassThru=$true; NoNewWindow=$true
    }
    $proc = Start-Process @processArgs
    try { $compilerExit = $proc.ExitCode } finally { $proc.Dispose() }

    $output = Get-Content -LiteralPath $stdout -Raw
    $errors = Get-Content -LiteralPath $stderr -Raw
    Write-Host $output
    if ($null -ne $errors) { Write-Host $errors }
    if ($compilerExit -ne 0) { throw "Pinned compile-only invocation failed (exit $compilerExit)" }

    $combined = $output + [Environment]::NewLine + $errors
    foreach ($header in @($windowsHeader,$wlanHeader,$dot11Header)) {
        $name = [IO.Path]::GetFileName($header)
        # Require Windows.h and wlanapi.h; windot11.h, if transitively included,
        # must also be the pinned SDK file. Parse the full drive-rooted include path
        # independent of the localized /showIncludes prefix, and resolve it exactly.
        $matched = @($combined -split '\r?\n' | Where-Object {
            $_ -match ('(?i)[\\/]' + [Regex]::Escape($name) + '\s*$')
        })
        if ($header -ine $dot11Header -and $matched.Count -lt 1) {
            throw "Missing required compiler include resolution: $name"
        }
        foreach ($line in $matched) {
            $pathMatch = [Regex]::Match($line, '(?i)([A-Z]:[\\/].*[\\/]' +
                [Regex]::Escape($name) + ')[ \t]*$')
            if (-not $pathMatch.Success) { throw "Unverified compiler include path: $name" }
            $includePath = Require-PlainFile $pathMatch.Groups[1].Value
            if (-not [string]::Equals($includePath,$header,[StringComparison]::OrdinalIgnoreCase)) {
                throw "Compiler include shadow or wrong SDK: $name"
            }
            Write-Host "WLAN_ABI_RESOLVED_INCLUDE=$includePath"
        }
    }

    if ($combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_ABI_COMPILER_MSC_VER=1944[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_ABI_COMPILER_MSC_FULL_VER=1944[0-9]{5}[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_ABI_COMPILER_MSC_BUILD=[0-9]+[ \t]*\r?$') {
        throw 'Missing pinned compiler static-assert markers'
    }

    # Check only the unlinked COFF object's machine field; do not load or run it.
    $obj = Require-PlainFile $object
    $stream = [IO.File]::OpenRead($obj)
    try {
        if ($stream.Length -lt 20) { throw 'Missing COFF object header' }
        if ($stream.ReadByte() -ne 0x64 -or $stream.ReadByte() -ne 0x86) {
            throw 'Expected AMD64 COFF object machine 0x8664'
        }
    } finally { $stream.Dispose() }
    Write-Host 'WLAN_ABI_AMD64_UNLINKED_OBJECT=CONFIRMED'
    $passed = $true
} finally {
    # Only exact files created by this gate are deleted; never recursive removal.
    $cleanupErrors = [Collections.Generic.List[string]]::new()
    foreach ($file in @($object,$stdout,$stderr,$batch)) {
        try {
            if (Test-Path -LiteralPath $file) {
                $safe = Require-PlainFile $file
                Remove-Item -LiteralPath $safe -Force -ErrorAction Stop
            }
            if (Test-Path -LiteralPath $file) { throw 'Temporary file retained' }
        } catch { $cleanupErrors.Add([IO.Path]::GetFileName($file)) }
    }
    try {
        $remaining = @(Get-ChildItem -LiteralPath $temp -Force)
        if ($remaining.Count -ne 0) { throw 'Unexpected temporary contents; not removed' }
        Remove-Item -LiteralPath $temp -ErrorAction Stop
        if (Test-Path -LiteralPath $temp) { throw 'Temporary directory retained' }
    } catch { $cleanupErrors.Add('temporary directory') }
    if ($cleanupErrors.Count -ne 0) {
        throw ('ABI gate exact cleanup failed: ' + ($cleanupErrors -join ', '))
    }
}
if (-not $passed) { throw 'ABI compile-only gate not completed' }
Write-Host 'WLAN_ABI_X64_SDK_COMPILE_ONLY_PASS'
