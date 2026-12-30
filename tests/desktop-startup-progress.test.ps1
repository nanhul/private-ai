# Synthetic tests for status display and parsing. No services are started.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\desktop-startup-progress.ps1')
$stages = @('initializing', 'ollama', 'assistant', 'webui', 'ready')
$previous = -1
foreach ($stage in $stages) {
    $display = Get-PrivateAIStartupDisplay $stage
    if ($display.Percent -le $previous -or $display.Percent -gt 100 -or -not $display.Text) {
        throw "Invalid progress display for $stage"
    }
    $previous = $display.Percent
}
if ((Get-PrivateAIStartupDisplay 'unknown').Step -ne 1) { throw 'Missing safe fallback' }
$file = [System.IO.Path]::GetTempFileName()
try {
    [System.IO.File]::WriteAllText($file, '{"state":"starting","stage":"assistant"}')
    if ((Read-PrivateAIStartupStatus $file).stage -ne 'assistant') { throw 'Valid status rejected' }
    [System.IO.File]::WriteAllText($file, '{')
    if ($null -ne (Read-PrivateAIStartupStatus $file)) { throw 'Malformed status accepted' }
    [System.IO.File]::WriteAllText($file, '{"state":"unexpected"}')
    if ($null -ne (Read-PrivateAIStartupStatus $file)) { throw 'Unknown state accepted' }
} finally {
    [System.IO.File]::Delete($file)
}
Write-Output 'Desktop startup progress synthetic tests passed.'
