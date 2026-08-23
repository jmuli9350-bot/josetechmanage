$ErrorActionPreference = 'Stop'

python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name JoseTechManage desktop/launcher.py
New-Item -ItemType Directory -Force static/downloads | Out-Null
Copy-Item dist/JoseTechManage.exe static/downloads/JoseTechManage.exe -Force
Write-Host "Built dist/JoseTechManage.exe"
Write-Host "Copied static/downloads/JoseTechManage.exe for deployment"