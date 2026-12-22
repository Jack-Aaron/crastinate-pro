$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    python -m PyInstaller --clean --noconfirm windows/crast.spec
    if ($LASTEXITCODE) { throw 'PyInstaller failed' }
    $compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (!(Test-Path $compiler)) { $compiler = 'ISCC.exe' }
    & $compiler windows/setup.iss
    if ($LASTEXITCODE) { throw 'Inno Setup failed' }
} finally {
    Pop-Location
}
