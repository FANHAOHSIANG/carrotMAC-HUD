param([switch]$Resume, [int]$Epochs=8, [int]$Batch=64)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
function Check-Native { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
Write-Host '[1/3] Checking CUDA environment'
$Python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) {
    py -3.12 -m venv .venv
    Check-Native
}
& $Python -c "import torch, torchvision; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
if ($LASTEXITCODE -ne 0) {
    & $Python -m pip install torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu126
    Check-Native
    & $Python -c "import torch, torchvision; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
    Check-Native
}
Write-Host '[2/3] CIFAR10 training and CUDA capacity checks'
$RunArgs=@('vision_capacity.py','--output','vision-results','--epochs',"$Epochs",'--batch',"$Batch")
if ($Resume) { $RunArgs += '--resume' }
& $Python -u @RunArgs
Check-Native
Write-Host "[3/3] Report: $PSScriptRoot\vision-results\vision-capacity-summary.json"
