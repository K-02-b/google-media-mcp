[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'google-media-mcp\venv-1.5.0'),
    [switch]$WithPixel,
    [switch]$InstallSkills,
    [switch]$RegisterCodex,
    [string]$McpName = 'google_media',
    [string]$AgyPath
)
$ErrorActionPreference = 'Stop'
$RootDir = Split-Path -Parent $PSScriptRoot
$Wheel = Get-Item -LiteralPath (Join-Path $RootDir 'dist\google_media_mcp-1.5.0-py3-none-any.whl')
$InstallDir = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($InstallDir)
if (Test-Path -LiteralPath $InstallDir) { throw "Install directory already exists: $InstallDir. Choose a new -InstallDir." }
if ($AgyPath) {
    $AgyPath = (Get-Item -LiteralPath $AgyPath).FullName
    if ([IO.Path]::GetExtension($AgyPath) -ne '.exe') { throw 'AgyPath must point to an executable .exe.' }
}
if (Get-Command py.exe -ErrorAction SilentlyContinue) { & py.exe -3 -m venv $InstallDir }
else { & python.exe -m venv $InstallDir }
if ($LASTEXITCODE -ne 0) { throw 'Unable to create a Python virtual environment.' }
$Python = Join-Path $InstallDir 'Scripts\python.exe'
$Launcher = Join-Path $InstallDir 'Scripts\google-media-mcp.exe'
$Package = $Wheel.FullName
if ($WithPixel) { $Package += '[pixel]' }
& $Python -m pip install --disable-pip-version-check $Package
if ($LASTEXITCODE -ne 0) { throw 'Wheel installation failed.' }
$SavedAgy = $env:GMM_AGY_PATH
try {
    if ($AgyPath) { $env:GMM_AGY_PATH = $AgyPath }
    & $Launcher doctor
    if ($LASTEXITCODE -ne 0) { throw 'Local doctor check failed.' }
} finally { $env:GMM_AGY_PATH = $SavedAgy }
if ($InstallSkills) {
    $CodexRoot = $env:CODEX_HOME
    if (-not $CodexRoot) { $CodexRoot = Join-Path $env:USERPROFILE '.codex' }
    $SkillRoot = Join-Path $CodexRoot 'skills'
    New-Item -ItemType Directory -Path $SkillRoot -Force | Out-Null
    foreach ($Name in @('google-image', 'google-tts', 'google-pixel-character')) {
        $Target = Join-Path $SkillRoot $Name
        if (Test-Path -LiteralPath $Target) { Write-Warning "Keeping existing Skill: $Target"; continue }
        Copy-Item -LiteralPath (Join-Path $RootDir "skills\$Name") -Destination $Target -Recurse
    }
}
if ($RegisterCodex) {
    $Codex = (Get-Command codex -ErrorAction Stop).Source
    $EntriesJson = & $Codex mcp list --json
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify existing MCP entries; refusing to overwrite.' }
    $Entries = ConvertFrom-Json -InputObject ($EntriesJson -join "`n")
    if ($Entries | Where-Object { $_.name -eq $McpName }) { throw "MCP entry already exists: $McpName" }
    $CodexArgs = @('mcp', 'add', $McpName, '--env', 'GMM_ALLOW_PAID_FALLBACK=false')
    if ($AgyPath) { $CodexArgs += @('--env', "GMM_AGY_PATH=$AgyPath") }
    $CodexArgs += @('--', $Launcher)
    & $Codex @CodexArgs
    if ($LASTEXITCODE -ne 0) { throw 'Codex MCP registration failed.' }
}
Write-Host "Installed: $Launcher"