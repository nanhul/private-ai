<# Startup status display. Progress represents completed stages, not time. #>
function Get-PrivateAIStartupDisplay {
    param([string]$Stage)
    switch ($Stage) {
        'initializing' { return @{ Text = 'Umgebung wird vorbereitet'; Percent = 5; Step = 1 } }
        'ollama' { return @{ Text = 'Ollama wird geprüft und gestartet'; Percent = 25; Step = 2 } }
        'assistant' { return @{ Text = 'Lokaler Assistent wird gestartet'; Percent = 55; Step = 3 } }
        'webui' { return @{ Text = 'Open WebUI wird gestartet'; Percent = 80; Step = 4 } }
        'ready' { return @{ Text = 'Oberfläche wird geöffnet'; Percent = 100; Step = 5 } }
        default { return @{ Text = 'Lokale Dienste werden geprüft'; Percent = 5; Step = 1 } }
    }
}

function Show-PrivateAIStartupProgress {
    param([string]$Stage, [int]$Elapsed = 0, [int]$Timeout = 0, [switch]$Announce)
    $display = Get-PrivateAIStartupDisplay $Stage
    $detail = "Schritt $($display.Step) von 5  |  $Elapsed s vergangen"
    if ($Timeout -gt 0) { $detail += "  |  Zeitlimit für diesen Schritt: $Timeout s" }
    if ($Announce) { Write-Host "$($display.Text) ..." }
    Write-Progress -Activity 'Private AI wird gestartet' -Status $display.Text `
        -CurrentOperation $detail -PercentComplete $display.Percent
}

function Read-PrivateAIStartupStatus {
    param([string]$Path)
    try {
        if (-not [System.IO.File]::Exists($Path)) { return $null }
        $status = [System.IO.File]::ReadAllText($Path) | ConvertFrom-Json
        if ($status.state -notin @('starting', 'ready', 'failed')) { return $null }
        return $status
    } catch {
        # A concurrent atomic replacement may briefly make the file unavailable.
        return $null
    }
}
