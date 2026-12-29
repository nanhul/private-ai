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

function Test-PrivateAIReady {
    $probe = Join-Path $project 'private_ai\service_probe.py'
    $services = @('ollama', 'assistant')
    if ($withWebUI) { $services += 'webui' }
    & $python $probe @services
    if ($LASTEXITCODE -eq 2) {
        throw 'Ein lokaler Port wird von einem unerwarteten Dienst verwendet.'
    }
    if ($LASTEXITCODE -gt 2) { throw 'Die Dienstprüfung ist fehlgeschlagen.' }
    return ($LASTEXITCODE -eq 0)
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

    & $python (Join-Path $project 'private_ai\data_lock.py') check
    if ($LASTEXITCODE -ne 0) {
        throw 'Private AI verwendet dieses Datenverzeichnis bereits oder die Sperre konnte nicht geprüft werden.'
    }
    . (Join-Path $project 'desktop-ownership.ps1')
    $port = 8765
    $env:LOCAL_AI_ASSISTANT_PORT = [string]$port
    # A healthy existing instance is never opened automatically.
    & $python (Join-Path $project 'private_ai\service_probe.py') assistant
    if ($LASTEXITCODE -eq 0) {
        throw 'Private AI läuft bereits. Öffne die Oberfläche bei Bedarf manuell.'
    }
    $portHelper = Join-Path $project 'private_ai\ports.py'
    & $python $portHelper available $port
    if ($LASTEXITCODE -ne 0) {
        $alternate = & $python $portHelper suggest
        if ($LASTEXITCODE -ne 0 -or -not $alternate) {
            throw 'Der Standardport ist belegt und kein alternativer Port ist verfügbar.'
        }
        Add-Type -AssemblyName System.Windows.Forms
        $answer = [System.Windows.Forms.MessageBox]::Show(
            "Port 8765 ist belegt. Möchtest du Port $alternate verwenden? Stelle anschließend in den Thunderbird-Bridge-Einstellungen denselben Port ein, damit die Verbindung funktioniert.",
            'Private AI', 'YesNo', 'Question')
        if ($answer -ne [System.Windows.Forms.DialogResult]::Yes) { return }
        $port = [int]$alternate
    }
    $env:LOCAL_AI_ASSISTANT_PORT = [string]$port
    # An existing listener cannot be tied to a process started by this click.
    & $python (Join-Path $project 'private_ai\service_probe.py') assistant
    if ($LASTEXITCODE -eq 0) {
        throw 'Private AI läuft bereits. Öffne die Oberfläche bei Bedarf manuell.'
    }
    if ($LASTEXITCODE -ne 1) {
        throw 'Der lokale Assistent-Port ist belegt oder konnte nicht geprüft werden.'
    }
    if (-not (Test-PrivateAIReady)) {
        # A minimized supervisor console lets the user stop its services with Ctrl+C.
        $launchArguments = @('launch.py', '--desktop', '--assistant-port', [string]$port)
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
    if ($null -eq $child -or -not (Test-PrivateAIListenerOwnership -Supervisor $child -Port $port)) {
        throw 'Die Herkunft des lokalen Assistenten konnte nicht geprüft werden. Der Browser wird nicht geöffnet.'
    }
    Start-Process "http://127.0.0.1:$port/"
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


