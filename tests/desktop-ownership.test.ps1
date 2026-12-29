# Synthetic tests for desktop-ownership.ps1. No network or process inspection.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\desktop-ownership.ps1')
$start = [datetime]::UtcNow
$root = [pscustomobject]@{ ProcessId = 10; ParentProcessId = 1; CreationDate = $start }
$middle = [pscustomobject]@{ ProcessId = 20; ParentProcessId = 10; CreationDate = $start.AddSeconds(1) }
$listener = [pscustomobject]@{ ProcessId = 30; ParentProcessId = 20; CreationDate = $start.AddSeconds(2) }
$other = [pscustomobject]@{ ProcessId = 40; ParentProcessId = 1; CreationDate = $start.AddSeconds(2) }
function Assert-Ownership($Expected, $ListenerId, $Records, $StartTime = $start) {
    $actual = Test-PrivateAIProcessAncestry -ListenerProcessId $ListenerId -RootProcessId 10 `
        -RootStartTime $StartTime -Processes $Records
    if ($actual -ne $Expected) { throw "Unexpected ownership result for process $ListenerId" }
}
Assert-Ownership $true 30 @($root, $middle, $listener)
Assert-Ownership $false 40 @($root, $middle, $listener, $other)
Assert-Ownership $false 30 @($root, $listener)
Assert-Ownership $false 30 @($root, $middle, $listener) $start.AddSeconds(5)
$reused = [pscustomobject]@{ ProcessId = 20; ParentProcessId = 10; CreationDate = $start.AddSeconds(3) }
Assert-Ownership $false 30 @($root, $reused, $listener)
$cycle = [pscustomobject]@{ ProcessId = 20; ParentProcessId = 30; CreationDate = $start.AddSeconds(2) }
Assert-Ownership $false 30 @($root, $cycle, $listener)
Write-Output 'Desktop ownership synthetic tests passed.'
