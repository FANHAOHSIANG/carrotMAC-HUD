$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$Python = Join-Path $PSScriptRoot '..\windows-kd-lab\.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { throw "Existing CUDA environment not found." }
& $Python -c "import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
if ($LASTEXITCODE -ne 0) { throw "CUDA check failed." }
& $Python -m pip install "huggingface_hub>=1.0,<2" "pyarrow>=16,<25"
if ($LASTEXITCODE -ne 0) { throw "Metadata dependency installation failed." }
Write-Host "Read https://huggingface.co/datasets/nvidia/PhysicalAI-Autonomous-Vehicles before continuing."
$answer = Read-Host "Have you accepted the NVIDIA dataset license and agreed to keep the data and reports private on this NVIDIA PC? Type YES"
if ($answer -cne 'YES') { throw "License confirmation required." }
& $Python -u .\nvidia_metadata_audit.py --accept-local-license
if ($LASTEXITCODE -ne 0) { throw "Metadata audit stopped. See error above." }
