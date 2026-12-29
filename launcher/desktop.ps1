$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root 'QA Studio.bat'
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @($root, $desktop)) {
    $link = Join-Path $folder 'QA Studio.lnk'
    $shortcut = $shell.CreateShortcut($link)
    if (Test-Path -LiteralPath $link) {
        if ($shortcut.TargetPath -ne $target) {
            Write-Warning "Keeping existing shortcut to another application at $link"
        }
        continue
    }
    $shortcut.TargetPath = $target
    $shortcut.WorkingDirectory = $root
    $shortcut.IconLocation = (Join-Path $root 'web\qa-studio.ico') + ',0'
    $shortcut.Description = 'QA Studio'
    $shortcut.Save()
}
