# Writes a Neon connection string from the clipboard into backend\.env, without
# showing it on screen.
#
# Usage (from anywhere):
#   powershell -ExecutionPolicy Bypass -File D:\projects\FarmTwin\backend\scripts\set-env-from-clipboard.ps1 DATABASE_URL
#   powershell -ExecutionPolicy Bypass -File D:\projects\FarmTwin\backend\scripts\set-env-from-clipboard.ps1 FARMTWIN_TEST_DATABASE_URL
#
# First click "Copy snippet" in Neon's Connect dialog (Connection pooling OFF).

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("DATABASE_URL", "FARMTWIN_TEST_DATABASE_URL")]
    [string]$Name
)

$ErrorActionPreference = "Stop"
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"

$value = (Get-Clipboard -Raw)
if ($null -eq $value) { $value = "" }
$value = $value.Trim()
# "Copy snippet" can include quotes or a psql prefix: keep only the URL itself
if ($value -match "(postgres(ql)?://[^\s'`"]+)") { $value = $Matches[1] }

if ($value -notmatch "^postgres(ql)?://[^@\s]+@ep-[a-z0-9-]+\.") {
    Write-Host "The clipboard does not hold a Neon connection string." -ForegroundColor Red
    Write-Host "It should start with postgresql:// and contain @ep-... (not https://console.neon.tech)."
    Write-Host "Click 'Copy snippet' in Neon's Connect dialog, then run this again. Nothing was changed."
    exit 1
}
if ($value -match "-pooler\.") {
    Write-Host "This is the POOLED URL (it contains '-pooler')." -ForegroundColor Red
    Write-Host "Switch 'Connection pooling' OFF in Neon's Connect dialog, copy again, and rerun. Nothing was changed."
    exit 1
}

# Read existing lines (if any), replace or add the variable, keep everything else.
$lines = @()
if (Test-Path $envFile) { $lines = @(Get-Content $envFile -Encoding UTF8) }
$found = $false
$out = foreach ($line in $lines) {
    if ($line -match "^\s*$([regex]::Escape($Name))\s*=") { $found = $true; "$Name=$value" }
    else { $line }
}
if (-not $found) { $out = @($out) + "$Name=$value" }
# Make sure the other expected keys exist (with blank or default values).
foreach ($pair in @(@("DATABASE_URL", ""), @("FARMTWIN_ENV", "dev"),
                    @("FARMTWIN_ADMIN_TOKEN_SHA256", ""), @("FARMTWIN_TEST_DATABASE_URL", ""))) {
    if (-not ($out | Where-Object { $_ -match "^\s*$($pair[0])\s*=" })) { $out = @($out) + "$($pair[0])=$($pair[1])" }
}

# UTF-8 without BOM, so Python reads the first key correctly
[System.IO.File]::WriteAllLines($envFile, [string[]]$out, (New-Object System.Text.UTF8Encoding($false)))
$hostId = ([regex]::Match($value, "@(ep-[a-z0-9-]+)\.")).Groups[1].Value
Write-Host "Saved $Name (host $hostId) to $envFile" -ForegroundColor Green
