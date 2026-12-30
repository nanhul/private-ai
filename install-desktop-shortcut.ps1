<#
.SYNOPSIS
Creates a Windows desktop shortcut for Private AI.
.DESCRIPTION
Run from the project directory. Use -WhatIf to inspect the destination
without creating a shortcut.
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param()

$ErrorActionPreference = 'Stop'
$launcher = Join-Path $PSScriptRoot 'start-desktop.ps1'
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$desktop = [Environment]::GetFolderPath([Environment+SpecialFolder]::DesktopDirectory)
if ([string]::IsNullOrWhiteSpace($desktop)) { throw 'Desktop folder could not be located.' }
if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw 'Desktop launcher not found.' }
if (-not (Test-Path -LiteralPath $powershell -PathType Leaf)) { throw 'Windows PowerShell not found.' }

$destination = Join-Path $desktop 'Private AI.lnk'
$arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $launcher + '" -FromShortcut'
$legacyArguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $launcher + '"'
if ($PSCmdlet.ShouldProcess($destination, 'Create Private AI desktop shortcut')) {
    $shell = New-Object -ComObject WScript.Shell
    if (Test-Path -LiteralPath $destination) {
        $existing = $shell.CreateShortcut($destination)
        if ($existing.TargetPath -ne $powershell -or
            $existing.Arguments -notin @($arguments, $legacyArguments)) {
            throw 'A different shortcut already uses the name Private AI.lnk. Rename it first.'
        }
    }
    $shortcut = $shell.CreateShortcut($destination)
    $shortcut.TargetPath = $powershell
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $PSScriptRoot
    $shortcut.Description = 'Start Private AI and open the local companion'
    $shortcut.Save()
    Write-Output "Shortcut created: $destination"
}
