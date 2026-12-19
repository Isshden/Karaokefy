$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$PY = Join-Path $PSScriptRoot 'runtime\python.exe'
$FFBIN = Join-Path $PSScriptRoot 'bin\ffmpeg\bin'

# Everything project-local: pip cache, TEMP (wheel unpack), HF model cache.
# System drive C: is never touched (it may be full).
$env:PIP_CACHE_DIR = Join-Path $PSScriptRoot '_cache\pip'
$env:TEMP = Join-Path $PSScriptRoot '_tmp'
$env:TMP = $env:TEMP
$env:HF_HOME = Join-Path $PSScriptRoot 'models\hf'
New-Item -ItemType Directory -Force $env:TEMP, $env:PIP_CACHE_DIR, $env:HF_HOME | Out-Null

$script:sw = [System.Diagnostics.Stopwatch]::StartNew()
function Step([string]$msg) {
  echo ""
  echo "=============================="
  echo $msg
  echo "=============================="
  $script:sw.Restart()
}
function Done([string]$note = '') {
  $t = $script:sw.Elapsed
  echo "   [ok] $($t.Minutes)min $($t.Seconds)s $note"
}

if (!(Test-Path $PY)) {
  Step '[1/4] Python 3.12 embeddable -> runtime\  (~10 MB)'
  New-Item -ItemType Directory -Force _tmp | Out-Null
  curl.exe -L -o _tmp\py.zip https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip
  Remove-Item runtime -Recurse -Force -ErrorAction SilentlyContinue
  Expand-Archive _tmp\py.zip -DestinationPath runtime -Force
  (Get-Content runtime\python312._pth) -replace '#import site', 'import site' | Set-Content runtime\python312._pth
  Add-Content runtime\python312._pth '..\src'
  curl.exe -sL -o _tmp\get-pip.py https://bootstrap.pypa.io/get-pip.py
  & $PY _tmp\get-pip.py -q
  Done
} else {
  echo '[1/4] python already in runtime\ - skip'
}

if (!(Test-Path (Join-Path $FFBIN 'ffmpeg.exe'))) {
  Step '[2/4] ffmpeg -> bin\  (~114 MB download, ~300 MB unpack in _tmp)'
  New-Item -ItemType Directory -Force _tmp | Out-Null
  curl.exe -L -o _tmp\ff.zip https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip
  Expand-Archive _tmp\ff.zip -DestinationPath _tmp\ff -Force
  $src = Get-ChildItem _tmp\ff -Recurse -Directory -Filter bin | Select-Object -First 1
  New-Item -ItemType Directory -Force $FFBIN | Out-Null
  Copy-Item "$($src.FullName)\*" $FFBIN -Recurse -Force
  Done
} else {
  echo '[2/4] ffmpeg already in bin\ - skip'
}

$idx = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { 'cu128' } else { 'cpu' }
$sz = if ($idx -eq 'cu128') { '~2.5 GB with CUDA' } else { '~200 MB CPU' }
Step "[3/4] torch ($idx) -> runtime\  ($sz) - pip bars below show speed and ETA"
& $PY -m pip install torch --index-url https://download.pytorch.org/whl/$idx --disable-pip-version-check
Done

Step '[4/4] requirements -> runtime\  (~150 MB: demucs, faster-whisper, yt-dlp, Pillow)'
& $PY -m pip install -r requirements.txt --disable-pip-version-check
Done

Step '[wx] whisperx env .venv-wx  (~300 MB: torch CPU + whisperx + ctranslate2)'
if (!(Test-Path .venv-wx\Scripts\python.exe)) {
  & $PY -m pip install virtualenv --disable-pip-version-check
  & $PY -m virtualenv --app-data _cache\vx .venv-wx
  & .venv-wx\Scripts\python.exe -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu --disable-pip-version-check
  & .venv-wx\Scripts\python.exe -m pip install whisperx==3.8.6 ctranslate2==4.8.2 --disable-pip-version-check
}
# fw 1.2.1 needs av.open(metadata_errors=...) — only in av<=18 (18.1.0 yanked -> 18.1.1)
& .venv-wx\Scripts\python.exe -m pip install av==18.1.1 --disable-pip-version-check
# GPU для whisperx/ctranslate2: cublas+cudnn DLL (легче чем full cu128 torch ~2.5GB)
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
  & .venv-wx\Scripts\python.exe -m pip install nvidia-cublas-cu12 nvidia-cudnn-cu12 --disable-pip-version-check
}
Done

Remove-Item _tmp -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item _cache -Recurse -Force -ErrorAction SilentlyContinue
echo ''
echo '=== Done. Run run.bat ==='
echo '=== Whisper models (~150 MB) download on first track, once ==='