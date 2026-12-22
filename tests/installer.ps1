# For a disposable GitHub-hosted Windows runner only. Exercise real HKCU registration.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Installer test requires a disposable hosted runner'
}
$env:CRAST_DEV_ISOLATED = '1'
$env:CRAST_TEST_DIR = Join-Path $env:RUNNER_TEMP 'crast sandbox'
$dest = Join-Path $env:LOCALAPPDATA 'Programs\Crastinate Pro'
$scheme = 'HKCU:\Software\Classes\crastinate-pro'
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Crastinate Pro.lnk'
$original = [Environment]::GetEnvironmentVariable('Path', 'User')
if ((Test-Path $dest) -or (Test-Path $scheme) -or (Test-Path $startup)) {
    throw 'Refusing to replace a prior install'
}
function Invoke-SetupProgram([string]$file) {
    $p = Start-Process -FilePath $file -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -PassThru
    if (!$p.WaitForExit(90000)) { throw 'Installer timeout' }
    if ($p.ExitCode) { throw "$file exited with $($p.ExitCode)" }
}
$setup = Resolve-Path 'dist\Crastinate-Pro-Setup.exe'
Invoke-SetupProgram $setup
try {
    $lock = Join-Path $env:CRAST_TEST_DIR 'worker.lock'
    for ($i = 0; $i -lt 50 -and !(Test-Path $lock); $i++) { Start-Sleep -Milliseconds 200 }
    if (!(Test-Path $lock)) { throw 'Worker did not start' }
    Invoke-SetupProgram $setup
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (@($userPath.Split(';') | Where-Object { $_ -eq $dest }).Count -ne 1) { throw 'Invalid user PATH' }
    $env:Path = "$userPath;$env:Path"
    if (!(Test-Path $startup) -or !(Test-Path "$scheme\shell\open\command")) { throw 'Registration missing' }
    if ((Get-Command crast.cmd).Source -ne "$dest\crast.cmd") { throw 'Wrong executable' }
    crast prob 'PowerShell & spaces' 'tomorrow 10am'
    if ($LASTEXITCODE) { throw 'PowerShell add failed' }
    $out = cmd.exe /d /c "crast what 1"
    if ($LASTEXITCODE -or ($out -join ' ') -notmatch 'PowerShell & spaces') { throw 'cmd.exe lookup failed' }
    crast later 1
    if ($LASTEXITCODE) { throw 'Installed file lock failed' }
    crast oops --last
    if ($LASTEXITCODE) { throw 'Installed undo failed' }
} finally {
    Invoke-SetupProgram "$dest\unins000.exe"
}
if ((Test-Path "$dest\crast.cmd") -or (Test-Path $startup) -or (Test-Path $scheme)) { throw 'Incomplete removal' }
if ([Environment]::GetEnvironmentVariable('Path', 'User') -ne $original) { throw 'User PATH changed' }
if (!(Test-Path "$env:CRAST_TEST_DIR\crast.db")) { throw 'Data removed' }
