# Check the Windows listener against the process started by this desktop launch.
# Process ownership is a point-in-time check and does not authenticate HTTP.
function Test-PrivateAIProcessAncestry {
    param(
        [long]$ListenerProcessId,
        [long]$RootProcessId,
        [datetime]$RootStartTime,
        [object[]]$Processes
    )
    $byId = @{}
    foreach ($process in $Processes) {
        $byId[[long]$process.ProcessId] = $process
    }
    $currentId = $ListenerProcessId
    $childTime = [datetime]::MaxValue
    $seen = @{}
    for ($i = 0; $i -lt 64; $i++) {
        if ($currentId -le 0 -or $seen.ContainsKey($currentId) -or
            -not $byId.ContainsKey($currentId)) { return $false }
        $seen[$currentId] = $true
        $process = $byId[$currentId]
        if ($null -eq $process.CreationDate) { return $false }
        $created = ([datetime]$process.CreationDate).ToUniversalTime()
        if ($created -gt $childTime) { return $false }
        if ($currentId -eq $RootProcessId) {
            # CIM and Process timestamps may have different precision.
            return ([math]::Abs(($created - $RootStartTime.ToUniversalTime()).TotalSeconds) -lt 1)
        }
        $childTime = $created
        $currentId = [long]$process.ParentProcessId
    }
    return $false
}

function Test-PrivateAIListenerOwnership {
    param([System.Diagnostics.Process]$Supervisor, [int]$Port = 8765)
    try {
        $Supervisor.Refresh()
        if ($Supervisor.HasExited) { return $false }
        $started = $Supervisor.StartTime
        $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop)
        if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1') {
            return $false
        }
        $processes = @(Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,CreationDate -ErrorAction Stop)
        $owned = Test-PrivateAIProcessAncestry -ListenerProcessId $listeners[0].OwningProcess `
            -RootProcessId $Supervisor.Id -RootStartTime $started -Processes $processes
        $Supervisor.Refresh()
        return ($owned -and -not $Supervisor.HasExited)
    } catch {
        return $false
    }
}
