<#
  Release do Music Studio: compila o .exe, cria o ZIP, etiqueta (tag) e publica no GitHub.

  Uso:   .\release.ps1                 # usa APP_VERSION de settings.py
         .\release.ps1 -Version 1.1.0  # força a versão
         .\release.ps1 -SkipBuild      # reutiliza dist\MusicStudio já compilado

  Requisitos: git, gh (autenticado) e o ambiente .venv (install.bat).
#>
[CmdletBinding()]
param(
    [string]$Version,
    [switch]$SkipBuild,
    [switch]$Resume,   # retoma um release cuja tag já foi criada/enviada mas o release no GitHub falhou
    [string]$Notes = ""
)
# "Continue": o PyInstaller/pip escrevem progresso em stderr; os erros são validados por código de saída.
$ErrorActionPreference = "Continue"
$env:OPENBLAS_NUM_THREADS = "1"
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Ambiente .venv em falta. Execute install.bat primeiro." }

if (-not $Version) {
    $m = Select-String -Path settings.py -Pattern 'APP_VERSION\s*=\s*"([^"]+)"'
    $Version = $m.Matches[0].Groups[1].Value
}
$tag = "v$Version"
$zip = "MusicStudio-$tag-win64.zip"
Write-Host "== Release $tag ==" -ForegroundColor Cyan

# 1. Pré-verificações
if (git status --porcelain) { throw "Há alterações por commitar. Faça commit antes do release." }
if (-not $Resume -and (git tag -l $tag)) { throw "A tag $tag já existe. Aumente APP_VERSION em settings.py." }
gh auth status | Out-Null
if ($LASTEXITCODE -ne 0) { throw "gh não está autenticado (gh auth login)." }

# 2. Auto-teste do motor
Write-Host "A correr auto-teste..." -ForegroundColor Cyan
& $py main.py --selftest
if ($LASTEXITCODE -ne 0) { throw "O auto-teste falhou." }

# 3. Build do .exe
if (-not $SkipBuild) {
    Get-Process MusicStudio -ErrorAction SilentlyContinue | Stop-Process -Force
    Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
    & $py -m pip install "pyinstaller>=6.10" -q
    & $py -m PyInstaller --noconfirm --noupx --windowed --icon assets/music_studio.ico --name MusicStudio `
        --collect-all imageio_ffmpeg `
        --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets `
        --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick `
        --exclude-module PySide6.QtQml --exclude-module tkinter main.py
    if ($LASTEXITCODE -ne 0) { throw "O build do PyInstaller falhou." }
}
$exe = "dist\MusicStudio\MusicStudio.exe"
if (-not (Test-Path $exe)) { throw "Executável não encontrado: $exe" }

# 4. Teste de arranque do .exe (2 tentativas: o 1.º arranque pode ser lento por causa do antivírus)
Get-Process MusicStudio -ErrorAction SilentlyContinue | Stop-Process -Force
$alive = $false
foreach ($try in 1..2) {
    Start-Process $exe | Out-Null
    Start-Sleep 10
    if (Get-Process MusicStudio -ErrorAction SilentlyContinue) { $alive = $true; break }
}
Get-Process MusicStudio -ErrorAction SilentlyContinue | Stop-Process -Force
if (-not $alive) { throw "O executável não arrancou (ver %APPDATA%\MusicStudio\music_studio.log)." }

# 5. ZIP
Remove-Item $zip -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory((Resolve-Path "dist\MusicStudio").Path, "$PWD\$zip", [IO.Compression.CompressionLevel]::Optimal, $true)
if ((Get-Item $zip).Length -lt 10MB) { throw "O ZIP ficou vazio ou truncado." }
$mb = [math]::Round((Get-Item $zip).Length / 1MB)
Write-Host "ZIP criado: $zip ($mb MB)" -ForegroundColor Green

# 6. Tag + push + release
if (-not $Notes) {
    $Notes = @"
## Music Studio $tag

Gerador de música ambiental, relaxante e instrumental para Windows 10/11.

**Instalação:** extraia o ZIP e execute ``MusicStudio\MusicStudio.exe`` (não precisa de Python nem FFmpeg).
Para correr a partir do código: ``install.bat`` e depois ``run.bat``.

As frequências são opções criativas de composição; não têm efeito médico ou terapêutico.
"@
}
if (-not $Resume) {
    git tag -a $tag -m "Music Studio $tag"
    if ($LASTEXITCODE -ne 0) { throw "git tag falhou." }
}
git push origin HEAD
if ($LASTEXITCODE -ne 0) { throw "git push falhou." }
git push origin $tag
if ($LASTEXITCODE -ne 0) { throw "git push da tag falhou." }
gh release create $tag $zip --title "Music Studio $tag" --notes $Notes --latest
if ($LASTEXITCODE -ne 0) { throw "A criação do release no GitHub falhou." }
Remove-Item $zip -ErrorAction SilentlyContinue
Write-Host "Release publicado: https://github.com/hardjunior/MusicStudio/releases/tag/$tag" -ForegroundColor Green
