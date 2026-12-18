$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$PY = Join-Path $PSScriptRoot 'runtime\python.exe'
$FFBIN = Join-Path $PSScriptRoot 'bin\ffmpeg\bin'

# Всё вооружаем в проект: pip-кэш, TEMP (распаковка wheel), HF-кэш моделей —
# системный диск C: не трогаем (на нём может не быть места).
$env:PIP_CACHE_DIR = Join-Path $PSScriptRoot '_cache\pip'
$env:TEMP = Join-Path $PSScriptRoot '_tmp'
$env:TMP = $env:TEMP
$env:HF_HOME = Join-Path $PSScriptRoot 'models\hf'
New-Item -ItemType Directory -Force $env:TEMP, $env:PIP_CACHE_DIR, $env:HF_HOME | Out-Null

if (!(Test-Path $PY)) {
  echo '[1/4] Python 3.12 embeddable into runtime\'
  New-Item -ItemType Directory -Force _tmp | Out-Null
  curl.exe -sL -o _tmp\py.zip https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip
  Remove-Item runtime -Recurse -Force -ErrorAction SilentlyContinue
  Expand-Archive _tmp\py.zip -DestinationPath runtime -Force
  (Get-Content runtime\python312._pth) -replace '#import site', 'import site' | Set-Content runtime\python312._pth
  Add-Content runtime\python312._pth '..\src'
  curl.exe -sL -o _tmp\get-pip.py https://bootstrap.pypa.io/get-pip.py
  & $PY _tmp\get-pip.py -q
}

if (!(Test-Path (Join-Path $FFBIN 'ffmpeg.exe'))) {
  echo '[2/4] ffmpeg into bin\'
  New-Item -ItemType Directory -Force _tmp | Out-Null
  curl.exe -sL -o _tmp\ff.zip https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
  Expand-Archive _tmp\ff.zip -DestinationPath _tmp\ff -Force
  $src = Get-ChildItem _tmp\ff -Recurse -Directory -Filter bin | Select-Object -First 1
  New-Item -ItemType Directory -Force $FFBIN | Out-Null
  Copy-Item "$($src.FullName)\*" $FFBIN -Recurse -Force
}

echo '[3/4] torch (GPU-детект)'
$idx = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { 'cu128' } else { 'cpu' }
& $PY -m pip install -q torch --index-url https://download.pytorch.org/whl/$idx

echo '[4/4] requirements'
& $PY -m pip install -q -r requirements.txt

echo '[wx] whisperx env .venv-wx'
if (!(Test-Path .venv-wx\Scripts\python.exe)) {
  & $PY -m pip install -q virtualenv
  & $PY -m virtualenv --app-data _cache\vx .venv-wx
  & .venv-wx\Scripts\python.exe -m pip install -q torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
  & .venv-wx\Scripts\python.exe -m pip install -q whisperx==3.8.6 ctranslate2==4.8.2
}

Remove-Item _tmp -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item _cache -Recurse -Force -ErrorAction SilentlyContinue
echo '=== Done. Run run.bat ==='