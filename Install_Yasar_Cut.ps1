# Run after publishing this source in your own GitHub repository.
$ErrorActionPreference = 'Stop'
$repo = Read-Host 'Paste your Yasar Cut HTTPS GitHub repository URL'
if ($repo -notmatch '^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$') {
    throw 'Use a normal HTTPS GitHub repository URL without credentials.'
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Install Git first: winget install --id Git.Git --exact' }
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Install Python 3.11 or 3.12 and add it to PATH.' }
$destination = Join-Path $env:LOCALAPPDATA 'YasarCut'
if (Test-Path $destination) { throw "Folder already exists: $destination. Open its existing launcher instead." }
& git clone -- $repo $destination
if ($LASTEXITCODE -ne 0) { throw 'Git clone failed. For a private repository, sign in through Git Credential Manager and retry.' }
$launcher = Join-Path $destination 'Start_Yasar_Cut.bat'
if (-not (Test-Path $launcher)) { throw 'The repository must contain the Yasar Cut app files at its root.' }
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $desktop 'Yasar Cut.lnk'))
$shortcut.TargetPath = $launcher
$shortcut.WorkingDirectory = $destination
$shortcut.Save()
Write-Host "Installed in $destination. Open the Yasar Cut desktop shortcut."
Write-Host 'Updates are checked on each launch. Your recordings remain in this folder.'
