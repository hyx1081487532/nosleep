# 一键打包成单个 exe（输出到 dist\nosleep.exe）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "没找到虚拟环境，先跑：py -3.13 -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt"
    exit 1
}

& $python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name nosleep `
    --icon "assets\icon.ico" `
    --add-data "assets;assets" `
    --add-data "music;music" `
    --exclude-module PySide6.QtWebEngineCore `
    --exclude-module PySide6.QtWebEngineWidgets `
    --exclude-module PySide6.QtWebEngineQuick `
    --exclude-module PySide6.QtQml `
    --exclude-module PySide6.QtQuick `
    --exclude-module PySide6.QtQuick3D `
    --exclude-module PySide6.QtCharts `
    --exclude-module PySide6.QtDataVisualization `
    --exclude-module PySide6.QtPdf `
    --exclude-module PySide6.QtDesigner `
    --exclude-module PySide6.QtTest `
    --exclude-module PySide6.QtBluetooth `
    --exclude-module PySide6.QtNfc `
    main.py

if ($LASTEXITCODE -eq 0) {
    Write-Host "√ 打包完成：dist\nosleep.exe"
} else {
    Write-Host "× 打包失败，看上面的报错"
}