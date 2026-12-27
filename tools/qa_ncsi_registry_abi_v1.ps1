# Isolated fixed NCSI registry ABI compile-only QA. No registry/API execution, link or binary launch.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$phase='PRECHECK'
$passed=$false; $cleanupOk=$false; $scratchOwned=$false; $cleanupAllowed=$true
$proc=$null; $started=$false; $temp=$null; $object=$null

function Get-SafePath([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value) -or -not [IO.Path]::IsPathFullyQualified($Value) -or
        $Value -match '[\x00-\x1F%!"^&|<>]') { throw 'Unexpected path' }
    $full=[IO.Path]::GetFullPath($Value)
    if ($full -match '[\x00-\x1F%!"^&|<>]') { throw 'Unexpected canonical path' }
    return $full
}
function Require-PlainFile([string]$Path) {
    $full=Get-SafePath $Path
    $item=Get-Item -LiteralPath $full -ErrorAction Stop
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        -not [string]::Equals($item.FullName,$full,[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected file' }
    return $item.FullName
}
function Require-PlainDirectory([string]$Path) {
    $full=Get-SafePath $Path
    $item=Get-Item -LiteralPath $full -ErrorAction Stop
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        -not [string]::Equals($item.FullName,$full,[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected directory' }
    return $item.FullName
}
function Require-Hash([string]$Label,[string]$Path,[string]$Expected) {
    $digest=(Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    if ($digest -cne $Expected) { throw 'Installed pin mismatch' }
    Write-Host "NCSI_REG_ABI_V1_PIN_$Label=$digest"
}
function Below-Root([string]$Path,[string]$Root) {
    return $Path.StartsWith($Root+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)
}

try {
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
        $env:GITHUB_RUN_ATTEMPT -cne '1' -or $env:GITHUB_EVENT_NAME -cne 'push' -or
        $env:GITHUB_REF -cne 'refs/heads/qa/ncsi-registry-abi-v1-20261228' -or $env:RUNNER_OS -cne 'Windows' -or
        $env:RUNNER_ARCH -cne 'X64' -or [IntPtr]::Size -ne 8 -or
        [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne [System.Runtime.InteropServices.Architecture]::X64 -or
        [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne [System.Runtime.InteropServices.Architecture]::X64 -or
        $env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z') { throw 'Hosted x64 checkout required' }
    Write-Host "NCSI_REG_ABI_V1_CHECKOUT=$env:GITHUB_SHA"
    Write-Host 'NCSI_REG_ABI_V1_ADMISSION=PASS HOSTED_ATTEMPT1_PUSH'

    $phase='PIN_PATHS'
    $workspace=Require-PlainDirectory $env:GITHUB_WORKSPACE
    $tools=Require-PlainDirectory (Join-Path $workspace 'tools')
    if (-not [string]::Equals($tools,(Get-SafePath $PSScriptRoot),[StringComparison]::OrdinalIgnoreCase)) { throw 'Wrong source directory' }
    $source=Require-PlainFile (Join-Path $tools 'qa_ncsi_registry_abi_v1.cpp')
    $script=Require-PlainFile $PSCommandPath
    $runnerTemp=Require-PlainDirectory $env:RUNNER_TEMP
    $programFiles=Require-PlainDirectory $env:ProgramFiles
    $programFiles86=Require-PlainDirectory ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)'))
    $systemRoot=Require-PlainDirectory $env:SystemRoot
    $system32=Require-PlainDirectory (Join-Path $systemRoot 'System32')
    $vs=Require-PlainDirectory (Join-Path $programFiles 'Microsoft Visual Studio\18\Enterprise')
    $vc=Require-PlainDirectory (Join-Path $vs 'VC\Tools\MSVC\14.44.35207')
    $clDir=Require-PlainDirectory (Join-Path $vc 'bin\Hostx64\x64')
    $cl=Require-PlainFile (Join-Path $clDir 'cl.exe')
    $vcInclude=Require-PlainDirectory (Join-Path $vc 'include')
    $sdk=Require-PlainDirectory (Join-Path $programFiles86 'Windows Kits\10\Include\10.0.26100.0')
    $sdkUm=Require-PlainDirectory (Join-Path $sdk 'um')
    $sdkShared=Require-PlainDirectory (Join-Path $sdk 'shared')
    $sdkUcrt=Require-PlainDirectory (Join-Path $sdk 'ucrt')
    $roots=@($vcInclude,$sdkUcrt,$sdkShared,$sdkUm)
    $windowsHeader=Require-PlainFile (Join-Path $sdkUm 'Windows.h')
    $regHeader=Require-PlainFile (Join-Path $sdkUm 'winreg.h')
    $errorHeader=Require-PlainFile (Join-Path $sdkShared 'winerror.h')
    $traitsHeader=Require-PlainFile (Join-Path $vcInclude 'type_traits')

    $phase='PIN_HASHES'
    # These two installed hashes and file version matched earlier independent
    # WLAN ABI QA; that pass does not establish the registry ABI. Capture exact
    # first-observed registry/error/traits header hashes and require unchanged
    # bytes through the compile, without pretending they were pre-pinned.
    $version=(Get-Item -LiteralPath $cl).VersionInfo.FileVersion
    if ($version -cne '19.44.35230.0') { throw 'Compiler version mismatch' }
    Require-Hash 'CL' $cl 'E87E78B3EF6580B75AEBDA843F8A22E874612D9F766344046551399F898EB226'
    Require-Hash 'WINDOWS_HEADER' $windowsHeader 'B337D661D03A4ABEFB7B86A2742CE1AD5D19B57CD8B858BD13E7BBCC1DBEEAAA'
    $registryHash=(Get-FileHash -LiteralPath $regHeader -Algorithm SHA256).Hash
    $errorHash=(Get-FileHash -LiteralPath $errorHeader -Algorithm SHA256).Hash
    $traitsHash=(Get-FileHash -LiteralPath $traitsHeader -Algorithm SHA256).Hash
    foreach ($digest in @($registryHash,$errorHash,$traitsHash)) {
        if ($digest -cnotmatch '\A[0-9A-F]{64}\z') { throw 'Unexpected header digest' }
    }
    Write-Host "NCSI_REG_ABI_V1_OBSERVED_REG_HEADER_SHA256=$registryHash"
    Write-Host "NCSI_REG_ABI_V1_OBSERVED_ERROR_HEADER_SHA256=$errorHash"
    Write-Host "NCSI_REG_ABI_V1_OBSERVED_TRAITS_HEADER_SHA256=$traitsHash"
    Write-Host 'NCSI_REG_ABI_V1_TARGET=x64 SDK=10.0.26100.0 MSVC=14.44.35207'
    Write-Host "NCSI_REG_ABI_V1_SOURCE_SHA256=$((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash)"
    Write-Host "NCSI_REG_ABI_V1_SCRIPT_SHA256=$((Get-FileHash -LiteralPath $script -Algorithm SHA256).Hash)"

    $phase='OWN_SCRATCH'
    $temp=Get-SafePath (Join-Path $runnerTemp ("lanpulse-ncsi-registry-abi-v1-"+[Guid]::NewGuid().ToString('N')))
    if (-not (Below-Root $temp $runnerTemp) -or (Test-Path -LiteralPath $temp)) { throw 'Scratch conflict' }
    $null=New-Item -ItemType Directory -Path $temp
    $scratchOwned=$true
    $temp=Require-PlainDirectory $temp
    $object=Get-SafePath (Join-Path $temp 'ncsi-registry-abi-v1.obj')

    $phase='DIRECT_CONFIG'
    $psi=[Diagnostics.ProcessStartInfo]::new()
    $psi.FileName=$cl
    $psi.WorkingDirectory=$temp
    $psi.UseShellExecute=$false
    $psi.CreateNoWindow=$true
    $psi.RedirectStandardOutput=$true
    $psi.RedirectStandardError=$true
    # No cmd, vcvars, PATH lookup, response file or ambient CL options.
    foreach ($key in @($psi.Environment.Keys)) {
        if ($key -in @('CL','_CL_','INCLUDE','LIB','LIBPATH')) { [void]$psi.Environment.Remove($key) }
    }
    $psi.Environment['PATH']=$clDir+';'+$system32
    $psi.Environment['VSLANG']='1033'
    $psi.Environment['TEMP']=$temp
    $psi.Environment['TMP']=$temp
    foreach ($arg in @('/nologo','/c','/Zl','/std:c++17','/W4','/WX','/showIncludes','/X',
                        '/D_WIN32_WINNT=0x0A00','/DWINVER=0x0A00')) { $psi.ArgumentList.Add($arg) }
    foreach ($root in $roots) { $psi.ArgumentList.Add('/I');$psi.ArgumentList.Add($root) }
    $psi.ArgumentList.Add('/Fo'+$object)
    $psi.ArgumentList.Add($source)
    $phase='DIRECT_START'
    $proc=[Diagnostics.Process]::new()
    $proc.StartInfo=$psi
    $cleanupAllowed=$false
    Write-Host 'NCSI_REG_ABI_V1_DIRECT_START=REQUEST'
    if (-not $proc.Start()) { throw 'Direct start unavailable' }
    $started=$true
    Write-Host 'NCSI_REG_ABI_V1_DIRECT_START=STARTED'

    # Bounded direct leader + concurrent bounded stdout/stderr reads; no
    # Start-Process -Wait tree wait, no second compile or broader process kill.
    $phase='DIRECT_DRAIN'
    $limit=1048576
    $out=[Text.StringBuilder]::new()
    $err=[Text.StringBuilder]::new()
    $obuf=[char[]]::new(4096);$ebuf=[char[]]::new(4096)
    $odone=$false;$edone=$false
    $otask=$proc.StandardOutput.ReadAsync($obuf,0,$obuf.Length)
    $etask=$proc.StandardError.ReadAsync($ebuf,0,$ebuf.Length)
    $clock=[Diagnostics.Stopwatch]::StartNew()
    while (-not ($odone -and $edone -and $proc.HasExited)) {
        if ($clock.ElapsedMilliseconds -ge 60000) { $phase='DIRECT_TIMEOUT';throw 'Bounded timeout' }
        if (-not $odone -and $otask.IsCompleted) {
            $n=$otask.GetAwaiter().GetResult()
            if ($n -eq 0) { $odone=$true }
            else {
                if ($out.Length+$n -gt $limit) { $phase='STDOUT_CAP';throw 'Bounded stdout' }
                [void]$out.Append($obuf,0,$n)
                $otask=$proc.StandardOutput.ReadAsync($obuf,0,$obuf.Length)
            }
        }
        if (-not $edone -and $etask.IsCompleted) {
            $n=$etask.GetAwaiter().GetResult()
            if ($n -eq 0) { $edone=$true }
            else {
                if ($err.Length+$n -gt $limit) { $phase='STDERR_CAP';throw 'Bounded stderr' }
                [void]$err.Append($ebuf,0,$n)
                $etask=$proc.StandardError.ReadAsync($ebuf,0,$ebuf.Length)
            }
        }
        if (-not ($odone -and $edone -and $proc.HasExited)) { Start-Sleep -Milliseconds 20 }
    }
    $cleanupAllowed=$true
    $exitCode=$proc.ExitCode
    Write-Host "NCSI_REG_ABI_V1_DIRECT_DRAIN=PASS OUT_CHARS=$($out.Length) ERR_CHARS=$($err.Length) EXIT=$exitCode"
    $combined=$out.ToString()+[Environment]::NewLine+$err.ToString()
    if ($exitCode -ne 0) {
        $phase='COMPILER_EXIT'
        # Compiler codes only; no arbitrary raw stdout/stderr content.
        $codes=@([regex]::Matches($combined,'\b(?:fatal error |error )C[0-9]{4}\b',[Text.RegularExpressions.RegexOptions]::IgnoreCase) |
            ForEach-Object {$_.Value.ToUpperInvariant()} | Sort-Object -Unique | Select-Object -First 20)
        if ($codes.Count -gt 0) { Write-Host "NCSI_REG_ABI_V1_COMPILER_CODES=$($codes -join ',')" }
        throw 'Compile-only invocation failed'
    }

    $phase='INCLUDE_PROVENANCE'
    $seen=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $includeCount=0
    foreach ($line in ($combined -split '\r?\n')) {
        if ($line -match '^\s*Note: including file:') {
            $m=[regex]::Match($line,'^\s*Note: including file:\s+([A-Za-z]:[\\/].+?)\s*$')
            if (-not $m.Success) { throw 'Unexpected include line' }
            $path=Require-PlainFile $m.Groups[1].Value
            $inside=$false
            foreach ($root in $roots) { if (Below-Root $path $root) { $inside=$true;break } }
            if (-not $inside) { throw 'Include outside pinned roots' }
            $name=[IO.Path]::GetFileName($path)
            if ($name -ieq 'Windows.h' -and $path -ine $windowsHeader) { throw 'Windows header shadow' }
            if ($name -ieq 'winreg.h' -and $path -ine $regHeader) { throw 'Registry header shadow' }
            if ($name -ieq 'winerror.h' -and $path -ine $errorHeader) { throw 'Error header shadow' }
            if ($name -ieq 'type_traits' -and $path -ine $traitsHeader) { throw 'Traits header shadow' }
            [void]$seen.Add($path);$includeCount++
        }
    }
    foreach ($required in @($windowsHeader,$regHeader,$errorHeader,$traitsHeader)) {
        if (-not $seen.Contains($required)) { throw 'Required include not observed' }
    }
    Write-Host "NCSI_REG_ABI_V1_INCLUDE_PROVENANCE=PASS COUNT=$includeCount WINREG=$($seen.Contains($regHeader)) WINERROR=$($seen.Contains($errorHeader))"
    Require-Hash 'CL_POST' (Require-PlainFile $cl) 'E87E78B3EF6580B75AEBDA843F8A22E874612D9F766344046551399F898EB226'
    Require-Hash 'WINDOWS_HEADER_POST' (Require-PlainFile $windowsHeader) 'B337D661D03A4ABEFB7B86A2742CE1AD5D19B57CD8B858BD13E7BBCC1DBEEAAA'
    if ((Get-FileHash -LiteralPath (Require-PlainFile $regHeader) -Algorithm SHA256).Hash -cne $registryHash -or
        (Get-FileHash -LiteralPath (Require-PlainFile $errorHeader) -Algorithm SHA256).Hash -cne $errorHash -or
        (Get-FileHash -LiteralPath (Require-PlainFile $traitsHeader) -Algorithm SHA256).Hash -cne $traitsHash) { throw 'Observed header bytes changed' }
    Write-Host "NCSI_REG_ABI_V1_OBSERVED_HEADER_SAME_BYTES=PASS REG=$registryHash ERROR=$errorHash TRAITS=$traitsHash"
    $macro=[regex]::Matches($combined,'(?m)(?:^|:[ \t]*)NCSI_REG_ABI_V1_HKLM_EXPANSION=([^\r\n]+)\r?$')
    if ($macro.Count -ne 1 -or ($macro[0].Groups[1].Value -replace '\s','') -cne '((HKEY)(ULONG_PTR)((LONG)0x80000002))') { throw 'HKLM predefined handle expansion mismatch' }
    Write-Host 'NCSI_REG_ABI_V1_HKLM_EXPANSION=PASS'
    if ($combined -notmatch '(?m)(?:^|:[ \t]*)NCSI_REG_ABI_V1_MSC_VER=1944[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)NCSI_REG_ABI_V1_MSC_FULL_VER=1944[0-9]{5}[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)NCSI_REG_ABI_V1_MSC_BUILD=[0-9]+[ \t]*\r?$') {
        throw 'Missing actual compiler markers'
    }
    Write-Host 'NCSI_REG_ABI_V1_ASSERTIONS=PASS'

    $phase='COFF_OBJECT'
    $obj=Require-PlainFile $object
    $stream=[IO.File]::OpenRead($obj)
    try {
        if ($stream.Length -lt 20 -or $stream.Length -gt 1048576 -or
            $stream.ReadByte() -ne 0x64 -or $stream.ReadByte() -ne 0x86) { throw 'Unexpected COFF object' }
        $stream.Position=18
        $low=$stream.ReadByte();$high=$stream.ReadByte()
        $characteristics=$low -bor ($high -shl 8)
        if (($characteristics -band 0x2002) -ne 0) { throw 'Executable or DLL object flags' }
        Write-Host "NCSI_REG_ABI_V1_AMD64_UNLINKED_OBJECT=PASS SIZE=$($stream.Length)"
    } finally { $stream.Dispose() }
    $passed=$true
} catch {
    # Failure classification only; no secret or arbitrary compiler content.
    Write-Host "NCSI_REG_ABI_V1_HOLD_PHASE=$phase"
} finally {
    if ($null -ne $proc) {
        try {
            if ($started -and -not $proc.HasExited) {
                # Only this owned direct leader; no process tree/global kill.
                $proc.Kill()
                if (-not $proc.WaitForExit(5000)) { $cleanupAllowed=$false }
                Write-Host 'NCSI_REG_ABI_V1_DIRECT_STOP=REQUESTED'
            }
            $proc.Dispose()
        } catch { $cleanupAllowed=$false;$passed=$false }
    }
    if ($scratchOwned -and $cleanupAllowed) {
        try {
            $temp=Require-PlainDirectory $temp
            if ($null -ne $object -and (Test-Path -LiteralPath $object)) {
                $obj=Require-PlainFile $object
                if (-not (Below-Root $obj $temp)) { throw 'Object ownership mismatch' }
                Remove-Item -LiteralPath $obj -Force -ErrorAction Stop
                if (Test-Path -LiteralPath $object) { throw 'Object retained' }
            }
            $remaining=@(Get-ChildItem -LiteralPath $temp -Force)
            if ($remaining.Count -ne 0) { throw 'Unexpected scratch contents retained' }
            Remove-Item -LiteralPath $temp -ErrorAction Stop
            if (Test-Path -LiteralPath $temp) { throw 'Scratch retained' }
            $cleanupOk=$true
            Write-Host 'NCSI_REG_ABI_V1_CLEANUP=PASS'
        } catch { Write-Host 'NCSI_REG_ABI_V1_CLEANUP=HOLD' }
    } elseif ($scratchOwned) {
        # No deletion under uncertain process/stdio ownership; hosted runner
        # teardown handles retained scratch. This can never be a PASS.
        Write-Host 'NCSI_REG_ABI_V1_CLEANUP=HOLD_UNCERTAIN'
    } else { Write-Host 'NCSI_REG_ABI_V1_CLEANUP=NO_SCRATCH' }
}
if (-not $passed -or -not $cleanupOk) { throw 'NCSI registry ABI V1 compile-only HOLD' }
Write-Host 'NCSI_REG_ABI_V1_X64_FIXED_DWORD_COMPILE_ONLY_PASS'
