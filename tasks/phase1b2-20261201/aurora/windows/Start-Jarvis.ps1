#Requires -Version 5.1
[CmdletBinding(DefaultParameterSetName='Connect')]
param(
    [Parameter(Mandatory, ParameterSetName='Preflight')][switch]$Preflight,
    [Parameter(ParameterSetName='Connect')][switch]$Diagnose,
    [Parameter(Mandatory, ParameterSetName='Connect')][ValidatePattern('\A[a-zA-Z_][a-zA-Z0-9_.-]{0,31}\z')][string]$SshUser,
    [Parameter(ParameterSetName='Connect')][ValidateRange(1024,65535)][int]$LocalPort = 18180,
    [Parameter(ParameterSetName='Connect')][ValidateRange(1024,65535)][int]$BackendPort = 18080,
    [Parameter(ParameterSetName='Connect')][ValidateRange(1,65535)][int]$SshPort = 22
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitProcess) {
    throw 'Use 64-bit PowerShell on Windows x64.'
}
$electron = Join-Path $PSScriptRoot 'electron.exe'
if (-not (Test-Path -LiteralPath $electron -PathType Leaf)) { throw 'Extract the complete portable ZIP before launching.' }

function New-ChildInfo([string]$File, [string]$Arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.WorkingDirectory = $PSScriptRoot
    foreach ($name in @('JARVIS_API_TOKEN','JARVIS_DESKTOP_PORT','NODE_OPTIONS','NODE_PATH','ELECTRON_RUN_AS_NODE','ELECTRON_DISABLE_SANDBOX','ELECTRON_NO_ATTACH_CONSOLE')) {
        $info.EnvironmentVariables.Remove($name)
    }
    $info.EnvironmentVariables['WS_NO_BUFFER_UTIL'] = '1'
    $info.EnvironmentVariables['WS_NO_UTF_8_VALIDATE'] = '1'
    return $info
}
function Stop-OwnedProcess($Process, [bool]$Window) {
    if ($null -eq $Process) { return }
    try {
        if (-not $Process.HasExited) {
            if ($Window) { [void]$Process.CloseMainWindow() }
            if (-not $Window -or -not $Process.WaitForExit(4000)) { $Process.Kill() }
            [void]$Process.WaitForExit(5000)
        }
    } finally { $Process.Dispose() }
}

$gui = $null
$tunnel = $null
$secret = $null
try {
    if ($Preflight) {
        $info = New-ChildInfo $electron '--window-check'
        $info.RedirectStandardOutput = $true
        $gui = [Diagnostics.Process]::Start($info)
        $output = $gui.StandardOutput.ReadToEndAsync()
        if (-not $gui.WaitForExit(45000) -or $gui.ExitCode -ne 0 -or
            -not $output.Wait(3000) -or ($output.Result -split '\r?\n') -cnotcontains '{"phase":"sandboxed_window"}') {
            throw 'Sandboxed JARVIS window preflight failed.'
        }
        Write-Output 'PASS: actual Windows JARVIS renderer preflight'
        return
    }
    $ssh = Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
    if (-not (Test-Path -LiteralPath $ssh -PathType Leaf)) { throw 'Windows OpenSSH Client is required.' }
    $forward = "127.0.0.1:${LocalPort}:127.0.0.1:${BackendPort}"
    $options = "-F none -N -T -a -x -o BatchMode=yes -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ExitOnForwardFailure=yes -o ConnectTimeout=8 -o ServerAliveInterval=10 -o ServerAliveCountMax=2"
    $tunnel = [Diagnostics.Process]::Start((New-ChildInfo $ssh "$options -p $SshPort -L $forward -l $SshUser 192.168.0.101"))
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    do {
        if ($tunnel.HasExited) { throw 'SSH exited. Check its diagnostic, trusted host key, key authentication and local port availability.' }
        $listener = Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $LocalPort -ErrorAction SilentlyContinue
        if ($listener -and $listener.OwningProcess -eq $tunnel.Id) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $listener -or $listener.OwningProcess -ne $tunnel.Id) { throw 'The SSH client did not acquire the requested loopback listener.' }
    $req = [Net.HttpWebRequest]::Create("http://127.0.0.1:$LocalPort/health")
    $req.Proxy = $null
    $req.AllowAutoRedirect = $false
    $req.Timeout = 4000
    $req.ReadWriteTimeout = 4000
    try { $response = $req.GetResponse() } catch { throw "SSH opened, but JARVIS health failed on Nexus loopback port $BackendPort. Check the foreground backend." }
    try {
        if ([int]$response.StatusCode -ne 200) { throw 'Backend health check failed.' }
        $reader = New-Object IO.StreamReader($response.GetResponseStream())
        try {
            $buffer = New-Object 'char[]' 4097
            $count = $reader.ReadBlock($buffer,0,$buffer.Length)
            if ($count -ge $buffer.Length) { throw 'Oversize health response.' }
            $health = (-join $buffer[0..($count-1)]) | ConvertFrom-Json
            if ($health.status -ne 'ok') { throw 'Unexpected JARVIS health response.' }
        } finally { $reader.Dispose() }
    } finally { $response.Dispose() }

    $secret = Read-Host 'Nexus development API bearer (hidden)' -AsSecureString
    if ($secret.Length -eq 0) { throw 'A development bearer is required.' }
    if ($tunnel.HasExited) { throw 'SSH disconnected before desktop startup.' }
    $diagnosticStart = [DateTime]::UtcNow
    $arguments = if ($Diagnose) { '--response-check' } else { '' }
    $info = New-ChildInfo $electron $arguments
    $info.EnvironmentVariables['JARVIS_DESKTOP_PORT'] = [string]$LocalPort
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    try {
        $info.EnvironmentVariables['JARVIS_API_TOKEN'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        $gui = [Diagnostics.Process]::Start($info)
    } finally {
        $info.EnvironmentVariables.Remove('JARVIS_API_TOKEN')
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    while (-not $gui.WaitForExit(200)) {
        if ($Diagnose -and $watch.Elapsed.TotalSeconds -ge 75) { throw 'Desktop diagnostic timed out.' }
        if ($tunnel.HasExited) { throw 'SSH disconnected. Relaunch to restore this conversation.' }
    }
    if ($gui.ExitCode -ne 0) { throw "Desktop exited with code $($gui.ExitCode)." }
    if ($Diagnose) {
        $report = Get-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'JarvisV2\Diagnostics\response-latest.json')
        if ($report.LastWriteTimeUtc -lt $diagnosticStart) { throw 'This run did not produce a report.' }
        Get-Content -Raw -LiteralPath $report.FullName
    }
} finally {
    if ($null -ne $secret) { $secret.Dispose() }
    try { Stop-OwnedProcess $gui $true } finally { Stop-OwnedProcess $tunnel $false }
}
