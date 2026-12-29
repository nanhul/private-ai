<#
.SYNOPSIS
Starts the local Private AI services and opens the companion when ready.
.DESCRIPTION
Used by the desktop shortcut. Existing healthy services are reused. The
background supervisor writes its output to data/logs.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
$supervisor = Join-Path $project 'launch.py'
$mutex = $null
$ownsMutex = $false
$child = $null
$withWebUI = Test-Path -LiteralPath (Join-Path $project '.webui-venv\Scripts\open-webui.exe') -PathType Leaf

function Test-LocalEndpoint {
    param([Parameter(Mandatory)][string]$Url)
    $response = $null
    try {
        $request = [System.Net.HttpWebRequest]::Create($Url)
        $request.Proxy = $null
        $request.Timeout = 1800
        $request.ReadWriteTimeout = 1800
        $response = $request.GetResponse()
        return ([int]$response.StatusCode -eq 200)
    } catch {
        return $false
    } finally {
        if ($null -ne $response) { $response.Dispose() }
    }
}

function Test-PrivateAIReady {
    return ((Test-LocalEndpoint 'http://127.0.0.1:11435/api/version') -and
            (Test-LocalEndpoint 'http://127.0.0.1:8765/') -and
            ((-not $withWebUI) -or (Test-LocalEndpoint 'http://127.0.0.1:8088/health')))
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'Die Python-Umgebung fehlt. Bitte richte Private AI zuerst ein. Hilfe findest du in README.md.'
    }
    if (-not (Test-Path -LiteralPath $supervisor -PathType Leaf)) {
        throw 'Die Datei launch.py wurde nicht gefunden.'
    }
    $mutex = [System.Threading.Mutex]::new($false, 'Local\PrivateAI.DesktopLaunch')
    try {
        $ownsMutex = $mutex.WaitOne(0)
    } catch [System.Threading.AbandonedMutexException] {
        $ownsMutex = $true
    }
    if (-not $ownsMutex) { return }

    if (-not (Test-PrivateAIReady)) {
        # A minimized supervisor console lets the user stop its services with Ctrl+C.
        $launchArguments = @('launch.py')
        if ($withWebUI) { $launchArguments += '--webui' }
        $child = Start-Process -FilePath $python -ArgumentList $launchArguments `
            -WorkingDirectory $project -WindowStyle Minimized -PassThru
        $deadline = (Get-Date).AddSeconds(420)
        while (-not (Test-PrivateAIReady)) {
            $child.Refresh()
            if ($child.HasExited) {
                throw 'Private AI konnte nicht starten. Details findest du in data\logs.'
            }
            if ((Get-Date) -ge $deadline) {
                throw 'Private AI ist noch nicht bereit. Prüfe das minimierte Startfenster und data\logs.'
            }
            Start-Sleep -Seconds 2
        }
    }
    Start-Process 'http://127.0.0.1:8765/'
} catch {
    # A shortcut has no visible console. Show a local error dialog instead.
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show(
        $_.Exception.Message, 'Private AI', 'OK', 'Error')
    exit 1
} finally {
    if ($ownsMutex -and $null -ne $mutex) { $mutex.ReleaseMutex() }
    if ($null -ne $mutex) { $mutex.Dispose() }
}
