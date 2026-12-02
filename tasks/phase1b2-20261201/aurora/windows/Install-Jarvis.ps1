#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Archive,
    [Parameter(Mandatory)][ValidatePattern('\A[0-9a-fA-F]{64}\z')][string]$Sha256
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitProcess) { throw 'Use 64-bit Windows PowerShell.' }
$actual = (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash
if ($actual -ne $Sha256) { throw 'ZIP hash differs from the Nexus build. Installation stopped.' }
$parent = Join-Path $env:LOCALAPPDATA 'JarvisV2\Builds'
[void][IO.Directory]::CreateDirectory($parent)
$target = Join-Path $parent $actual.ToLowerInvariant()
if (Test-Path -LiteralPath $target) { throw "Build already exists. Launch its Start-Jarvis.ps1 at $target" }
$staging = Join-Path $parent ([Guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $staging -ErrorAction Stop)
try {
    Expand-Archive -LiteralPath $Archive -DestinationPath $staging
    & (Join-Path $staging 'Start-Jarvis.ps1') -Preflight
    [IO.Directory]::Move($staging, $target)
} finally {
    if ([IO.Directory]::Exists($staging)) { [IO.Directory]::Delete($staging, $true) }
}
Write-Output "Installed at $target"
