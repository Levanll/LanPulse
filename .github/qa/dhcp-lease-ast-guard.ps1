param([Parameter(Mandatory=$true)][string]$Root)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
function Check([bool]$ok) { if (-not $ok) { throw 'DHCP lease AST gate failed' } }
function Read-Text([string]$name) { [IO.File]::ReadAllText((Join-Path $Root $name),[Text.UTF8Encoding]::new($false,$true)) }
function Parse-Only([string]$src) {
    $tokens=$null
    $errors=$null
    $parsed=[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors)
    Check ($errors.Count -eq 0)
    return $parsed
}
function Commands($ast) {
    @($ast.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst]},$true))
}
function Methods($ast,[string[]]$allow) {
    foreach ($method in $ast.FindAll({param($n) $n -is [System.Management.Automation.Language.InvokeMemberExpressionAst]},$true)) {
        Check ($method.Member -is [System.Management.Automation.Language.StringConstantExpressionAst] -and $method.Member.Value -cin $allow)
    }
}
function Assert-Names($commands,[string[]]$allowed,[int]$dynamic) {
    $unknown=0
    foreach ($command in $commands) {
        $name=$command.GetCommandName()
        if ($null -ne $name) { Check ($name -cin $allowed); continue }
        $unknown++
        $first=$command.CommandElements[0]
        Check ($command.InvocationOperator -eq [System.Management.Automation.Language.TokenKind]::Ampersand)
        if ($first -is [System.Management.Automation.Language.VariableExpressionAst]) {
            Check ($first.VariablePath.UserPath -ceq 'read' -and $command.CommandElements.Count -eq 2 -and
                   $command.CommandElements[1].Extent.Text -ceq '$index')
        } else {
            Check ($first -is [System.Management.Automation.Language.ScriptBlockExpressionAst] -and $command.CommandElements.Count -eq 1)
        }
    }
    Check ($unknown -eq $dynamic)
}
$project=Read-Text 'projector.txt'
$fixture=Read-Text 'fixture.txt'
$production=Read-Text 'production.txt'
$projectAst=Parse-Only $project
$fixtureAst=Parse-Only $fixture
$productionAst=Parse-Only $production
$projectNames=@('Get-LeaseIndex','Convert-LeaseDmtf','Get-LeaseTiming','Read-LeaseWmiProperty','Project-LeaseRow','Observe-Lease')
$projectMethods=@('TryParse','TryParseExact','Substring','Parse','new','FromMinutes','Abs','GetType','Replace','StartNew','Stop','Dispose','ToString')
$prodCommands=@(Commands $productionAst)
Assert-Names $prodCommands ($projectNames+@('Microsoft.PowerShell.Management\Get-WmiObject','Select-Object','ConvertTo-Json')) 2
Methods $productionAst $projectMethods
$provider=@($prodCommands | Where-Object { $_.GetCommandName() -ceq 'Microsoft.PowerShell.Management\Get-WmiObject' })
Check ($provider.Count -eq 1)
$expected="Microsoft.PowerShell.Management\Get-WmiObject -Namespace 'root\cimv2' -Class 'Win32_NetworkAdapterConfiguration' -Filter ('InterfaceIndex='+"+'$canonical'+") -Property InterfaceIndex,DHCPEnabled,DHCPLeaseObtained,DHCPLeaseExpires -ErrorAction Stop 2>"+'$null'+" 3>"+'$null'+" 4>"+'$null'+" 5>"+'$null'+" 6>"+'$null'
Check ($provider[0].Extent.Text -ceq $expected)
$select=@($prodCommands | Where-Object {$_.GetCommandName() -ceq 'Select-Object'})
Check ($select.Count -eq 1 -and $select[0].Extent.Text -ceq 'Select-Object -First 2')
Check ($production.Contains($project))
Check ($production.Contains("Observe-Lease "+'$readLease'+" '123'"))
Write-Output 'QA_DHCP_LEASE_PRODUCTION_AST_ONLY=PASS'
Assert-Names @(Commands $projectAst) $projectNames 1
Methods $projectAst $projectMethods
$fixtureNames=@('Assert-Lease','Utc-Lease','Convert-LeaseDmtf','Get-LeaseTiming','Project-LeaseRow','Write-Output')
Assert-Names @(Commands $fixtureAst) $fixtureNames 0
Methods $fixtureAst @('ParseExact','AddSeconds','FromSeconds','SpecifyKind')
$fixtureTypes=@($fixtureAst.FindAll({param($n) $n -is [System.Management.Automation.Language.TypeExpressionAst] -or $n -is [System.Management.Automation.Language.TypeConstraintAst]},$true))
foreach ($type in $fixtureTypes) { Check ($type.TypeName.FullName -notmatch '(?i)management|wmi|cim') }
$combined=$project+"`n"+$fixture
$combinedAst=Parse-Only $combined
Assert-Names @(Commands $combinedAst) ($projectNames+$fixtureNames) 1
Write-Output 'QA_DHCP_LEASE_SYNTHETIC_AST_NO_PROVIDER=PASS'
# The only execution is the reviewed projector definitions + fixture.
# No provider delegate or production wrapper is loaded or executed.
& ([ScriptBlock]::Create($combined))
