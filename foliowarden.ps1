# FolioWarden on Windows (experimental: nobody has tried it yet). This only finds Python, the logic is in backend\windows.py.
#
#   powershell -ExecutionPolicy Bypass -File foliowarden.ps1 [command]
#
#   install | uninstall [--dry-run|--yes], open (the default), start, stop, restart, status, check, backup,
#   encrypt, decrypt, encryption, password, address, window

$command = if ($args.Count) { [string]$args[0] } else { 'open' }
$own = Join-Path $PSScriptRoot 'python\python.exe'      # only the installer brings it
$venv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'

$python = $null
$prefix = @()
if (Test-Path -LiteralPath $own) {
    $python = $own
# install and uninstall make and remove .venv, so they need a Python from outside it
} elseif ($command -notin @('install', 'uninstall') -and (Test-Path -LiteralPath $venv)) {
    $python = $venv
} else {
    foreach ($candidate in @(@('py', '-3'), @('python'), @('python3'))) {
        if (-not (Get-Command $candidate[0] -CommandType Application -ErrorAction SilentlyContinue)) { continue }
        [string[]]$more = @($candidate | Select-Object -Skip 1)
        # python.exe may only be the link to the Microsoft Store, so it has to run
        $global:LASTEXITCODE = 1
        & $candidate[0] @more -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' *> $null
        if ($LASTEXITCODE -eq 0) {
            $python = $candidate[0]
            $prefix = $more
            break
        }
    }
}
if (-not $python) {
    Write-Host 'Python 3.12 or newer is missing. Install it from https://www.python.org/downloads/windows/ and run this again.'
    exit 1
}

& $python @prefix (Join-Path $PSScriptRoot 'backend\windows.py') @args
exit $LASTEXITCODE
