param([int]$Epochs=12,[int]$Batch=64)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$Python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
Write-Host '[1/2] Checking existing CUDA environment'
if (-not (Test-Path $Python)) { throw "Run the first Windows CUDA setup before this lab." }
& $Python -c "import torch, torchvision; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
if ($LASTEXITCODE -ne 0) { throw "Existing CUDA environment check failed." }
Write-Host '[2/2] Training, capacity audit, generic export. Existing checkpoints resume automatically.'
& $Python -u .\one_shot.py --output one-shot-results --epochs $Epochs --batch $Batch
if ($LASTEXITCODE -ne 0) { throw "See one-shot-results\one-shot-summary.json" }
Write-Host "Report: $PSScriptRoot\one-shot-results\one-shot-summary.json"
