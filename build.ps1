param([string]$Python = ".\.buildenv\Scripts\python.exe", [string]$OutputDirectory = "dist")
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath $Python)) {
    py -3.13 -m venv .buildenv
    if ($LASTEXITCODE) { throw "Unable to create Python 3.13 environment" }
    & $Python -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
}
& $Python -c "import ssl; assert ssl.HAS_PSK; from app import application, icon; app=application(); assert icon('logo').pixmap(96,96).save('sunny.ico')"
if ($LASTEXITCODE) { throw "Python 3.13 with TLS-PSK and PyQt5 required" }
& $Python -m PyInstaller --noconfirm --onefile --windowed --name SunnyDesk --version-file windows-version.txt --hidden-import dxcam.processor._numpy_kernels --copy-metadata dxcam --copy-metadata numpy --copy-metadata comtypes --distpath $OutputDirectory --icon sunny.ico --noupx --exclude-module tkinter --exclude-module PyQt5.QtWebEngineWidgets app.py
if ($LASTEXITCODE) { throw "Build failed" }
Copy-Item -LiteralPath relay.py -Destination $OutputDirectory
if (Test-Path -LiteralPath README.md) { Copy-Item -LiteralPath README.md -Destination $OutputDirectory }

