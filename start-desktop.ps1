<#
.SYNOPSIS
Starts the local Private AI services and opens the companion when ready.
.DESCRIPTION
The visible console reports startup stages. Press Ctrl+C to stop the
supervisor and the services it started.
#>
[CmdletBinding()]
param([switch]$FromShortcut)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
Set-Location -LiteralPath $project
$python = Join-Path $project '.venv\Scripts\python.exe'
$supervisor = Join-Path $project 'launch.py'
$mutex = $null
$ownsMutex = $false
$child = $null
$childHandle = $null
$statusFile = $null
$stopFile = $null
$failure = $null
$withWebUI = Test-Path -LiteralPath (Join-Path $project '.webui-venv\Scripts\open-webui.exe') -PathType Leaf
. (Join-Path $project 'desktop-startup-progress.ps1')

try {
    Write-Host 'Private AI wird vorbereitet. Bitte lass dieses Fenster geöffnet.'
    Show-PrivateAIStartupProgress -Stage 'initializing' -Announce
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
    if (-not $ownsMutex) { throw 'Private AI wird bereits gestartet. Bitte warte auf das andere Fenster.' }

    $port = 8765
    $env:LOCAL_AI_ASSISTANT_PORT = [string]$port
    & $python (Join-Path $project 'private_ai\service_probe.py') assistant
    if ($LASTEXITCODE -eq 0) {
        throw 'Private AI läuft bereits. Öffne die Oberfläche bei Bedarf manuell.'
    }
    Write-Host 'Die Datensperre wird geprüft …'
    & $python (Join-Path $project 'private_ai\data_lock.py') check
    switch ($LASTEXITCODE) {
        0 { }
        1 { throw 'Ein anderer Assistent verwendet das Datenverzeichnis. Beende ihn im ursprünglichen Startfenster und versuche es erneut.' }
        default { throw 'Die Datensperre konnte nicht geprüft werden. Prüfe, ob das Datenverzeichnis vorhanden und beschreibbar ist.' }
    }
    . (Join-Path $project 'desktop-ownership.ps1')
    $portHelper = Join-Path $project 'private_ai\ports.py'
    & $python $portHelper available $port
    if ($LASTEXITCODE -ne 0) {
        $alternate = & $python $portHelper suggest
        if ($LASTEXITCODE -ne 0 -or -not $alternate) {
            throw 'Der Standardport ist belegt und kein alternativer Port ist verfügbar.'
        }
        $answer = Read-Host "Port 8765 ist belegt. Möchtest du Port $alternate verwenden? (j/N)"
        if ($answer -notin @('j', 'ja', 'y', 'yes')) { return }
        $port = [int]$alternate
        Write-Host "Bitte stelle anschließend in den Thunderbird-Bridge-Einstellungen ebenfalls Port $port ein."
    }
    $env:LOCAL_AI_ASSISTANT_PORT = [string]$port
    & $python (Join-Path $project 'private_ai\service_probe.py') assistant
    if ($LASTEXITCODE -eq 0) { throw 'Private AI läuft bereits. Öffne die Oberfläche bei Bedarf manuell.' }
    if ($LASTEXITCODE -ne 1) { throw 'Der lokale Assistent-Port ist belegt oder konnte nicht geprüft werden.' }

    $statusFile = Join-Path ([System.IO.Path]::GetTempPath()) ('private-ai-startup-' + [guid]::NewGuid().ToString('N') + '.json')
    $stopFile = $statusFile + '.stop'
    $launchArguments = @('launch.py', '--desktop', '--assistant-port', [string]$port,
        '--startup-status-file', ('"' + $statusFile + '"'),
        '--desktop-stop-file', ('"' + $stopFile + '"'))
    if ($withWebUI) { $launchArguments += '--webui' }
    # Share this console so Ctrl+C reaches the supervisor as well.
    $child = Start-Process -FilePath $python -ArgumentList $launchArguments -WorkingDirectory $project -NoNewWindow -PassThru
    $childHandle = $child.Handle
    $deadline = [DateTime]::UtcNow.AddSeconds(420)
    $lastStage = ''
    while ($true) {
        $status = Read-PrivateAIStartupStatus -Path $statusFile
        if ($null -ne $status) {
            if ($status.state -eq 'failed') {
                $message = [string]$status.message
                if (-not $message) { $message = 'Private AI konnte nicht starten.' }
                if ($status.log_name -in @('ollama', 'assistant', 'webui')) {
                    $message += " Details findest du in data\logs\$($status.log_name).log."
                }
                throw $message
            }
            if ($status.stage -ne $lastStage -or $status.state -eq 'ready') {
                Show-PrivateAIStartupProgress -Stage $status.stage -Elapsed $status.elapsed_seconds -Timeout $status.timeout_seconds -Announce
                $lastStage = $status.stage
            } else {
                Show-PrivateAIStartupProgress -Stage $status.stage -Elapsed $status.elapsed_seconds -Timeout $status.timeout_seconds
            }
            if ($status.state -eq 'ready') { break }
        }
        $child.Refresh()
        if ($child.HasExited) {
            throw "Der Startprozess wurde mit Code $($child.ExitCode) beendet. Prüfe data\logs."
        }
        if ([DateTime]::UtcNow -gt $deadline) {
            throw 'Der Start dauert zu lange. Prüfe data\logs und versuche es erneut.'
        }
        Start-Sleep -Milliseconds 250
    }
    Write-Progress -Activity 'Private AI wird gestartet' -Completed
    # The supervisor publishes its final startup status only once.
    Remove-Item -LiteralPath $statusFile -Force -ErrorAction SilentlyContinue
    if (-not (Test-PrivateAIListenerOwnership -Supervisor $child -Port $port)) {
        throw 'Die Herkunft des lokalen Assistenten konnte nicht geprüft werden. Der Browser wird nicht geöffnet.'
    }
    Start-Process "http://127.0.0.1:$port/"
    Write-Host "Private AI läuft auf http://127.0.0.1:$port/"
    Write-Host 'Drücke Ctrl+C, um die von diesem Fenster gestarteten Dienste zu stoppen.'
    $mutex.ReleaseMutex()
    $ownsMutex = $false
    while (-not $child.WaitForExit(500)) { }
    if ($child.ExitCode -ne 0) {
        throw "Der Startprozess wurde mit Code $($child.ExitCode) beendet. Prüfe data\logs."
    }
} catch {
    Write-Progress -Activity 'Private AI wird gestartet' -Completed
    $failure = $_.Exception.Message
    Write-Host ("Fehler: " + $failure) -ForegroundColor Red
} finally {
    Write-Progress -Activity 'Private AI wird gestartet' -Completed
    if ($null -ne $child) {
        try {
            # Ask the supervisor to clean up its own services. Leave the marker
            # in place if it cannot exit promptly.
            if (-not $child.HasExited) {
                $marker = [System.IO.File]::Open($stopFile, [System.IO.FileMode]::CreateNew)
                $marker.Dispose()
                if (-not $child.WaitForExit(15000)) {
                    Write-Host 'Der Startprozess reagiert noch nicht. Die Stoppanforderung bleibt aktiv.' -ForegroundColor Yellow
                }
            }
        } catch { Write-Host 'Der eigene Startprozess konnte nicht beendet werden.' -ForegroundColor Yellow }
        $childExited = $child.HasExited
        $child.Dispose()
    } else {
        $childExited = $true
    }
    if ($childExited) {
        if ($statusFile -and (Test-Path -LiteralPath $statusFile)) {
            Remove-Item -LiteralPath $statusFile -Force -ErrorAction SilentlyContinue
        }
        if ($stopFile -and (Test-Path -LiteralPath $stopFile)) {
            Remove-Item -LiteralPath $stopFile -Force -ErrorAction SilentlyContinue
        }
    }
    if ($ownsMutex -and $null -ne $mutex) { $mutex.ReleaseMutex() }
    if ($null -ne $mutex) { $mutex.Dispose() }
}
if ($failure) {
    if ($FromShortcut) {
        [void](Read-Host 'Drücke Enter zum Schließen')
    } else {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show($failure, 'Private AI', 'OK', 'Error')
    }
    exit 1
}
