param([switch]$OnlyScore)
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$gpuPython = Join-Path $project '中华再造善本_合璧事类备要/_analysis/ocr_pilot/venv/Scripts/python.exe'
$python = Join-Path $project '.venv/Scripts/python.exe'
$previousPath = $env:PYTHONPATH
$previousEncoding = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    if (-not $OnlyScore) {
        $env:PYTHONPATH = @(
            (Join-Path $PSScriptRoot '运行缓存/VL18依赖')
            (Join-Path $PSScriptRoot '运行缓存/通古依赖')
        ) -join [IO.Path]::PathSeparator
        & $gpuPython (Join-Path $PSScriptRoot '新版识别.py') --compare
        if ($LASTEXITCODE -ne 0) { throw 'GPU 识别未完成' }
        $env:PYTHONPATH = $previousPath
        & $python (Join-Path $PSScriptRoot '新版互校.py') --compare
        if ($LASTEXITCODE -ne 0) { throw '双版本识别结果未通过检查' }
    }
    & $python (Join-Path $PSScriptRoot '新版复评.py')
    if ($LASTEXITCODE -ne 0) { throw '复评未完成' }
    & $python (Join-Path $PSScriptRoot '差异核验.py')
    if ($LASTEXITCODE -ne 0) { throw '重文还原或最新点校稿核验未完成' }
} finally {
    $env:PYTHONPATH = $previousPath
    $env:PYTHONUTF8 = $previousEncoding
}
