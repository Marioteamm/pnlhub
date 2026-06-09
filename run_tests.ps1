# У PowerShell: .\run_tests.ps1  (з поточної папки проєкту; без ".\" скрипт не знайдеться)
Set-Location -LiteralPath $PSScriptRoot
$py = Join-Path $PSScriptRoot "venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $py)) {
    Write-Error "venv not found. Run: python -m venv venv && venv\Scripts\pip install -r requirements.txt"
    exit 1
}
& $py -m unittest discover -s tests -p "test_*.py" -v @args
exit $LASTEXITCODE
