[CmdletBinding()]
param(
    [string]$Python = (Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'),
    [string]$InnoCompiler,
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'

if (!(Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Crea .venv con Python 3.13 x64 o proporciona su ruta mediante -Python.'
}
$Python = (Resolve-Path -LiteralPath $Python).Path
& $Python -c "import sys, platform; sys.exit(not (sys.platform == 'win32' and platform.machine().upper() == 'AMD64' and sys.version_info[:2] == (3, 13)))"
if ($LASTEXITCODE -ne 0) {
    throw 'Se requiere Python 3.13 x64 para Windows.'
}

if (!$SkipInstaller -and !$InnoCompiler) {
    $candidates = @(
        (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    )
    $InnoCompiler = $candidates | Where-Object {
        $_ -and (Test-Path -LiteralPath $_ -PathType Leaf)
    } | Select-Object -First 1
}
if (!$SkipInstaller) {
    if (!$InnoCompiler -or !(Test-Path -LiteralPath $InnoCompiler -PathType Leaf)) {
        throw 'Instala Inno Setup 6 o proporciona la ruta de ISCC.exe con -InnoCompiler.'
    }
    $InnoCompiler = (Resolve-Path -LiteralPath $InnoCompiler).Path
}

$env:KIVY_DPI = '96'
$env:KIVY_METRICS_DENSITY = '1'
$env:KIVY_NO_ARGS = '1'

Push-Location (Join-Path $PSScriptRoot '..')
try {
    & $Python -m PyInstaller --noconfirm --clean scripts\wynik_windows.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller terminó con el código $LASTEXITCODE."
    }
    if (!$SkipInstaller) {
        & $InnoCompiler scripts\wynik_installer.iss
        if ($LASTEXITCODE -ne 0) {
            throw "Inno Setup terminó con el código $LASTEXITCODE."
        }
    }
} finally {
    Pop-Location
}
