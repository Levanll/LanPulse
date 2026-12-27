# Isolated fixed WLAN PHY capability ABI compile-only QA. No WLAN/API execution, link or binary launch.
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
    Write-Host "WLAN_PHY_ABI_V1_PIN_$Label=$digest"
}
function Below-Root([string]$Path,[string]$Root) {
    return $Path.StartsWith($Root+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)
}

try {
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_OS -cne 'Windows' -or
        $env:RUNNER_ARCH -cne 'X64' -or [IntPtr]::Size -ne 8 -or
        [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne [System.Runtime.InteropServices.Architecture]::X64 -or
        [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne [System.Runtime.InteropServices.Architecture]::X64 -or
        $env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z') { throw 'Hosted x64 checkout required' }
    Write-Host "WLAN_PHY_ABI_V1_CHECKOUT=$env:GITHUB_SHA"

    $phase='PIN_PATHS'
    $workspace=Require-PlainDirectory $env:GITHUB_WORKSPACE
    $tools=Require-PlainDirectory (Join-Path $workspace 'tools')
    if (-not [string]::Equals($tools,(Get-SafePath $PSScriptRoot),[StringComparison]::OrdinalIgnoreCase)) { throw 'Wrong source directory' }
    $source=Require-PlainFile (Join-Path $tools 'qa_wlan_phy_capability_abi_v1.cpp')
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
    $wlanHeader=Require-PlainFile (Join-Path $sdkUm 'wlanapi.h')
    $dot11Header=Require-PlainFile (Join-Path $sdkShared 'windot11.h')
    $traitsHeader=Require-PlainFile (Join-Path $vcInclude 'type_traits')

    $phase='PIN_HASHES'
    # These installed hashes and file version also matched prior independent
    # radio compile-only QA V2. That pass does not establish this PHY ABI.
    $version=(Get-Item -LiteralPath $cl).VersionInfo.FileVersion
    if ($version -cne '19.44.35230.0') { throw 'Compiler version mismatch' }
    Require-Hash 'CL' $cl 'E87E78B3EF6580B75AEBDA843F8A22E874612D9F766344046551399F898EB226'
    Require-Hash 'WINDOWS_HEADER' $windowsHeader 'B337D661D03A4ABEFB7B86A2742CE1AD5D19B57CD8B858BD13E7BBCC1DBEEAAA'
    Require-Hash 'WLAN_HEADER' $wlanHeader 'F0B3981DA287AA2F45D9D954C6B2EC7C59CAD408E516AB75F2C85F06C3951E62'
    Require-Hash 'DOT11_HEADER' $dot11Header 'A7845EA0A2F4142294528B2FDC8D180645DC3917129BC83B55D3B6953932CA3D'
    Write-Host 'WLAN_PHY_ABI_V1_TARGET=x64 SDK=10.0.26100.0 MSVC=14.44.35207'
    Write-Host "WLAN_PHY_ABI_V1_SOURCE_SHA256=$((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash)"
    Write-Host "WLAN_PHY_ABI_V1_SCRIPT_SHA256=$((Get-FileHash -LiteralPath $script -Algorithm SHA256).Hash)"

    $phase='OWN_SCRATCH'
    $temp=Get-SafePath (Join-Path $runnerTemp ("lanpulse-wlan-phy-abi-v1-"+[Guid]::NewGuid().ToString('N')))
    if (-not (Below-Root $temp $runnerTemp) -or (Test-Path -LiteralPath $temp)) { throw 'Scratch conflict' }
    $null=New-Item -ItemType Directory -Path $temp
    $scratchOwned=$true
    $temp=Require-PlainDirectory $temp
    $object=Get-SafePath (Join-Path $temp 'wlan-phy-capability-abi-v1.obj')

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
    Write-Host 'WLAN_PHY_ABI_V1_DIRECT_START=REQUEST'
    if (-not $proc.Start()) { throw 'Direct start unavailable' }
    $started=$true
    Write-Host 'WLAN_PHY_ABI_V1_DIRECT_START=STARTED'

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
    Write-Host "WLAN_PHY_ABI_V1_DIRECT_DRAIN=PASS OUT_CHARS=$($out.Length) ERR_CHARS=$($err.Length) EXIT=$exitCode"
    $combined=$out.ToString()+[Environment]::NewLine+$err.ToString()
    if ($exitCode -ne 0) {
        $phase='COMPILER_EXIT'
        # Compiler codes only; no arbitrary raw stdout/stderr content.
        $codes=@([regex]::Matches($combined,'\b(?:fatal error |error )C[0-9]{4}\b',[Text.RegularExpressions.RegexOptions]::IgnoreCase) |
            ForEach-Object {$_.Value.ToUpperInvariant()} | Sort-Object -Unique | Select-Object -First 20)
        if ($codes.Count -gt 0) { Write-Host "WLAN_PHY_ABI_V1_COMPILER_CODES=$($codes -join ',')" }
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
            if ($name -ieq 'wlanapi.h' -and $path -ine $wlanHeader) { throw 'WLAN header shadow' }
            if ($name -ieq 'windot11.h' -and $path -ine $dot11Header) { throw 'DOT11 header shadow' }
            if ($name -ieq 'type_traits' -and $path -ine $traitsHeader) { throw 'Traits header shadow' }
            [void]$seen.Add($path);$includeCount++
        }
    }
    foreach ($required in @($windowsHeader,$wlanHeader,$dot11Header,$traitsHeader)) {
        if (-not $seen.Contains($required)) { throw 'Required include not observed' }
    }
    Write-Host "WLAN_PHY_ABI_V1_INCLUDE_PROVENANCE=PASS COUNT=$includeCount DOT11=$($seen.Contains($dot11Header))"
    Write-Host "WLAN_PHY_ABI_V1_TRAITS_SHA256=$((Get-FileHash -LiteralPath $traitsHeader -Algorithm SHA256).Hash)"
    if ($combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_PHY_ABI_V1_MSC_VER=1944[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_PHY_ABI_V1_MSC_FULL_VER=1944[0-9]{5}[ \t]*\r?$' -or
        $combined -notmatch '(?m)(?:^|:[ \t]*)WLAN_PHY_ABI_V1_MSC_BUILD=[0-9]+[ \t]*\r?$') {
        throw 'Missing actual compiler markers'
    }
    Write-Host 'WLAN_PHY_ABI_V1_ASSERTIONS=PASS'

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
        Write-Host "WLAN_PHY_ABI_V1_AMD64_UNLINKED_OBJECT=PASS SIZE=$($stream.Length)"
    } finally { $stream.Dispose() }
    $passed=$true
} catch {
    # Failure classification only; no secret or arbitrary compiler content.
    Write-Host "WLAN_PHY_ABI_V1_HOLD_PHASE=$phase"
} finally {
    if ($null -ne $proc) {
        try {
            if ($started -and -not $proc.HasExited) {
                # Only this owned direct leader; no process tree/global kill.
                $proc.Kill()
                if (-not $proc.WaitForExit(5000)) { $cleanupAllowed=$false }
                Write-Host 'WLAN_PHY_ABI_V1_DIRECT_STOP=REQUESTED'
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
            Write-Host 'WLAN_PHY_ABI_V1_CLEANUP=PASS'
        } catch { Write-Host 'WLAN_PHY_ABI_V1_CLEANUP=HOLD' }
    } elseif ($scratchOwned) {
        # No deletion under uncertain process/stdio ownership; hosted runner
        # teardown handles retained scratch. This can never be a PASS.
        Write-Host 'WLAN_PHY_ABI_V1_CLEANUP=HOLD_UNCERTAIN'
    } else { Write-Host 'WLAN_PHY_ABI_V1_CLEANUP=NO_SCRATCH' }
}
if (-not $passed -or -not $cleanupOk) { throw 'WLAN PHY ABI V1 compile-only HOLD' }
Write-Host 'WLAN_PHY_ABI_V1_X64_FIXED_CAPABILITY_COMPILE_ONLY_PASS'
