$ErrorActionPreference = 'Stop'

$SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$InstallDir = Join-Path $env:LOCALAPPDATA 'Programs\ScreenGeminiSidebar'
$AppDataDir = Join-Path $env:APPDATA 'ScreenGeminiSidebar'
$LegacyDesktopDir = Join-Path ([Environment]::GetFolderPath('Desktop')) 'screen-gemini-sidebar'
$LegacyConfig = Join-Path $LegacyDesktopDir 'config.json'
$TargetConfig = Join-Path $AppDataDir 'config.json'

Write-Host '[1/5] Generating Liquid Glass app icon...'
Push-Location $SourceDir
try {
    & python icon_gen.py
    if ($LASTEXITCODE -ne 0) { throw 'icon_gen.py failed' }
} finally {
    Pop-Location
}

$IconPath = Join-Path $SourceDir 'assets\app_icon.ico'
$CscCandidates = @(
    'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe',
    'C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe',
    'C:\Windows\Microsoft.NET\Framework\v3.5\csc.exe'
)
$CscPath = $CscCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $CscPath) {
    throw 'C# compiler (csc.exe) not found in Windows .NET Framework directories.'
}

Write-Host '[2/5] Compiling native Windows GUI launcher (屏识 AI.exe)...'
$BuiltExe = Join-Path $SourceDir '屏识 AI.exe'
$LauncherCs = Join-Path $SourceDir 'launcher.cs'
& $CscPath /nologo /target:winexe /optimize+ /r:System.Windows.Forms.dll "/win32icon:$IconPath" "/out:$BuiltExe" $LauncherCs
if ($LASTEXITCODE -ne 0) { throw 'csc.exe compilation failed' }

Write-Host '[3/5] Preserving user config.json in AppData...'
New-Item -ItemType Directory -Path $AppDataDir -Force | Out-Null
if ((Test-Path $LegacyConfig) -and (-not (Test-Path $TargetConfig))) {
    Copy-Item -Path $LegacyConfig -Destination $TargetConfig -Force
    $srcLen = (Get-Item $LegacyConfig).Length
    $dstLen = (Get-Item $TargetConfig).Length
    if ($srcLen -ne $dstLen) {
        throw "Config migration length mismatch: $srcLen != $dstLen"
    }
    Write-Host "Migrated config.json ($dstLen bytes) -> $TargetConfig"
}

Write-Host "[4/5] Installing runtime files to $InstallDir..."
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $InstallDir 'assets') -Force | Out-Null

$RuntimeFiles = @(
    'app.py',
    'config.py',
    'win_utils.py',
    'capture.py',
    'gemini_client.py',
    'ai_client.py',
    'markdown_view.py',
    'glass_widgets.py',
    'ui_sidebar.py',
    'icon_gen.py',
    '屏识 AI.exe'
)
foreach ($f in $RuntimeFiles) {
    Copy-Item -Path (Join-Path $SourceDir $f) -Destination (Join-Path $InstallDir $f) -Force
}
Copy-Item -Path $IconPath -Destination (Join-Path $InstallDir 'assets\app_icon.ico') -Force

$StaleSplash = Join-Path $InstallDir 'splash.py'
if (Test-Path $StaleSplash) {
    Remove-Item -Path $StaleSplash -Force
}

Write-Host '[5/5] Creating Desktop and Start Menu shortcuts...'
$InstalledExe = Join-Path $InstallDir '屏识 AI.exe'
$InstalledIcon = Join-Path $InstallDir 'assets\app_icon.ico'
$WshShell = New-Object -ComObject WScript.Shell

$DesktopShortcutPath = Join-Path ([Environment]::GetFolderPath('Desktop')) '屏识 AI.lnk'
$StartMenuDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
$StartMenuShortcutPath = Join-Path $StartMenuDir '屏识 AI.lnk'

foreach ($lnkPath in @($DesktopShortcutPath, $StartMenuShortcutPath)) {
    $sc = $WshShell.CreateShortcut($lnkPath)
    $sc.TargetPath = $InstalledExe
    $sc.WorkingDirectory = $InstallDir
    $sc.IconLocation = "$InstalledIcon,0"
    $sc.Description = '屏识 AI - 多模型一键智能识屏侧边栏 (by tianx)'
    $sc.Save()
    Write-Host "Shortcut created: $lnkPath"
}

Write-Host 'INSTALL_SUCCESS'
