$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $projectRoot 'venv\Scripts\python.exe'
$manageScript = Join-Path $projectRoot 'backend\manage.py'
$runtimePath = Join-Path $projectRoot 'backend\runtime'
New-Item -ItemType Directory -Path $runtimePath -Force | Out-Null
$workerPidPath = Join-Path $runtimePath 'order-deadlines.pid'
if (Test-Path -LiteralPath $workerPidPath) {
    $workerId = 0
    if ([int]::TryParse((Get-Content -LiteralPath $workerPidPath -Raw).Trim(), [ref]$workerId)) {
        $existing = Get-CimInstance Win32_Process -Filter "ProcessId = $workerId" -ErrorAction SilentlyContinue
        if ($existing -and $existing.CommandLine -and $existing.CommandLine.Contains($manageScript) -and $existing.CommandLine.Contains('check_order_deadlines')) {
            Write-Output "Order notification worker already running: $workerId"
            return
        }
    }
}
$worker = Start-Process -FilePath $pythonPath -ArgumentList @('-u', ('"{0}"' -f $manageScript), 'check_order_deadlines', '--watch', '--interval', '300') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtimePath 'order-deadlines.out.log') -RedirectStandardError (Join-Path $runtimePath 'order-deadlines.err.log')
Set-Content -LiteralPath $workerPidPath -Value $worker.Id
Write-Output "Started order notification worker: $($worker.Id)"
