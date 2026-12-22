$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')

try {
    $pythonRoot = python -c "import sys; print(sys.base_prefix)"
    if ($LASTEXITCODE) { throw 'Python runtime unavailable' }

    $stage = Join-Path (Get-Location) 'dist\crast-native'

    if (Test-Path $stage) {
        Remove-Item $stage -Recurse -Force
    }

    $runtime = New-Item -ItemType Directory -Path "$stage\runtime" -Force

    foreach ($item in @(
        'python.exe',
        'pythonw.exe',
        'python3.dll',
        'python312.dll',
        'vcruntime140.dll',
        'vcruntime140_1.dll',
        'DLLs',
        'Lib',
        'tcl',
        'LICENSE.txt'
    )) {
        $source = Join-Path $pythonRoot $item
        if (!(Test-Path $source)) {
            throw "Missing runtime component: $source"
        }
        Copy-Item $source $runtime.FullName -Recurse -Force
    }

    # Remove development tools and packages not needed by Crastinate Pro.
    foreach ($item in @(
        'Lib\site-packages',
        'Lib\test',
        'Lib\idlelib',
        'Lib\ensurepip',
        'Lib\turtledemo',
        'Lib\pydoc_data',
        'Lib\venv'
    )) {
        $path = Join-Path $runtime.FullName $item
        if (Test-Path $path) {
            Remove-Item $path -Recurse -Force
        }
    }

    Get-ChildItem $runtime.FullName -Directory -Recurse -Filter '__pycache__' |
        Sort-Object FullName -Descending |
        Remove-Item -Recurse -Force

    Copy-Item bin/crastlib $stage -Recurse
    Copy-Item windows/cli.py $stage
    Copy-Item windows/worker.py $stage
    Copy-Item windows/crast.cmd $stage
    Copy-Item LICENSE $stage

    & "$stage\runtime\python.exe" -c "import sqlite3, tkinter, ctypes; print('Runtime dependencies OK')"
    if ($LASTEXITCODE) { throw 'Runtime validation failed' }

    $compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (!(Test-Path $compiler)) { $compiler = 'ISCC.exe' }

    & $compiler windows/setup.iss
    if ($LASTEXITCODE) { throw 'Inno Setup failed' }
} finally {
    Pop-Location
}
