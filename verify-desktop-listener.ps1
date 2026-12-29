[CmdletBinding()]
param([Parameter(Mandatory = $true)][int]$RootProcessId)

$ErrorActionPreference = 'Stop'
try {
    . (Join-Path $PSScriptRoot 'desktop-ownership.ps1')
    $rootProcess = Get-Process -Id $RootProcessId -ErrorAction Stop
    if (Test-PrivateAIListenerOwnership -Supervisor $rootProcess) { exit 0 }
} catch {
    # Any inspection failure leaves ownership unverified.
}
exit 1
