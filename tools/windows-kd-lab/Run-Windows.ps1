param([switch]$Resume, [int]$Epochs=5)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Check-Native { if ($LASTEXITCODE -ne 0) { throw "Previous command failed: $LASTEXITCODE" } }
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { throw "Install or update the official NVIDIA driver first." }
nvidia-smi
Check-Native
if (-not (Test-Path .venv\Scripts\python.exe)) {
    py -3.12 -m venv .venv
    Check-Native
}
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $Python -m pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu126
Check-Native
& $Python -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'; print(torch.cuda.get_device_name(0))"
Check-Native
$RunArgs = @('distill.py','--output','results','--epochs',"$Epochs")
if ($Resume) { $RunArgs += '--resume' }
& $Python @RunArgs
Check-Native
Write-Host "Report: $PSScriptRoot\results\summary.json"
