# Synthetic-only fixture; append to _PROJECT_PS in an isolated Windows PowerShell.
# It deliberately does not load _PROVIDER_PS or call Observe-Lease.
$ErrorActionPreference='Stop'
function Assert-Lease([bool]$ok) { if (-not $ok) { throw 'Synthetic lease assertion failed' } }
function Utc-Lease([string]$text) {
    return [DateTime]::ParseExact($text,'yyyyMMddHHmmss',[Globalization.CultureInfo]::InvariantCulture,
        ([Globalization.DateTimeStyles]::AssumeUniversal -bor [Globalization.DateTimeStyles]::AdjustToUniversal))
}
$utc=Utc-Lease '20261225120000'
Assert-Lease ((Convert-LeaseDmtf '20261225120000.000000+000') -ceq $utc)
Assert-Lease ((Convert-LeaseDmtf '20261225173000.000000+330') -ceq $utc)
Assert-Lease ((Convert-LeaseDmtf '20261225040000.000000-480') -ceq $utc)
Assert-Lease ((Convert-LeaseDmtf '20261226020000.000000+840') -ceq $utc)
Assert-Lease ((Convert-LeaseDmtf '20261224220000.000000-840') -ceq $utc)
Assert-Lease ((Convert-LeaseDmtf '20240229003000.000000+060') -ceq (Utc-Lease '20240228233000'))
$exact=Convert-LeaseDmtf '20261225120000.123456+000'
Assert-Lease ($exact.Kind -eq [DateTimeKind]::Utc -and $exact.Ticks -eq ($utc.Ticks+1234560))
foreach ($bad in @($null,42,$true,'','20260229010000.000000+000','20261325120000.000000+000',
                    '20261225120060.000000+000','20261225120000.000000+841',
                    '20261225120000.000000-841','20261225120000.000000+***',
                    '20261225120000.******+000','00000001120000.000000:000',
                    '20261225120000.000000000','20261225120000.000000+000 ',
                    "20261225120000.000000+000`n",'19691231120000.000000+000',
                    '99991231120000.000000+000','20261225120000.00000+000')) {
    Assert-Lease ($null -eq (Convert-LeaseDmtf $bad))
}
$start=$utc
$end=$utc.AddSeconds(2)
$elapsed=[TimeSpan]::FromSeconds(2)
$old='20261225100000.000000+000'
foreach ($case in @(
    @($old,'20261225115959.000000+000','expired'),
    @($old,'20261225120000.000000+000','unknown'),
    @($old,'20261225120001.000000+000','unknown'),
    @($old,'20261225120002.000000+000','unknown'),
    @($old,'20261225120003.000000+000','within_hour'),
    @($old,'20261225130000.000000+000','within_hour'),
    @($old,'20261225130001.000000+000','unknown'),
    @($old,'20261225130002.000000+000','unknown'),
    @($old,'20261225130003.000000+000','later'),
    @('20261225120000.000000+000','20261225130003.000000+000','later'),
    @('20261225120001.000000+000','20261225130003.000000+000','unknown'),
    @($old,$old,'unknown'),
    @($old,'20261225090000.000000+000','unknown'),
    @($null,'20261225130003.000000+000','unknown'),
    @($old,$null,'unknown'))) {
    Assert-Lease ((Get-LeaseTiming $case[0] $case[1] $start $end $elapsed) -ceq $case[2])
}
$future='20261225140000.000000+000'
Assert-Lease ((Get-LeaseTiming $old $future $start ($start.AddSeconds(-1)) $elapsed) -ceq 'unknown')
Assert-Lease ((Get-LeaseTiming $old $future $start $end ([TimeSpan]::FromSeconds(-1))) -ceq 'unknown')
Assert-Lease ((Get-LeaseTiming $old $future $start $end ([TimeSpan]::FromSeconds(6))) -ceq 'unknown')
Assert-Lease ((Get-LeaseTiming $old $future $start $end ([TimeSpan]::FromSeconds(0))) -ceq 'unknown')
Assert-Lease ((Get-LeaseTiming $old $future ([DateTime]::SpecifyKind($start,[DateTimeKind]::Unspecified)) $end $elapsed) -ceq 'unknown')
# Only PSCustomObject/empty collections. Do not construct any System.Management
# object: even unbound WMI adapters may lazily query the native namespace.
Assert-Lease ((Project-LeaseRow @() '1' $start $end $elapsed).state -ceq 'none')
Assert-Lease ((Project-LeaseRow @([pscustomobject]@{},[pscustomobject]@{}) '1' $start $end $elapsed).state -ceq 'multiple')
Assert-Lease ((Project-LeaseRow @([pscustomobject]@{ClassPath=[pscustomobject]@{ClassName='Win32_NetworkAdapterConfiguration';NamespacePath='root/cimv2'}}) '1' $start $end $elapsed).state -ceq 'unavailable')
Write-Output 'QA_DHCP_LEASE_SYNTHETIC_TIME_AND_PLAIN_WRONG_TYPE=PASS'
