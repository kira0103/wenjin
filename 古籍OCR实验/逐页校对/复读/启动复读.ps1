param(
    [ValidateRange(1, 128)][int]$Batch = 64,
    [switch]$SeedOnly,
    [string[]]$First = @('xj-033', 'qj-007', 'xj-049', 'wj-035', 'hj-009', 'qj-054')
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../..").Path
$cache = "$root/运行缓存"
$program = "$root/../中华再造善本_合璧事类备要/_analysis/ocr_pilot/venv/Scripts/python.exe"
$environment = @{}
$settings = @{
    PYTHONPATH = "$cache/VL18依赖;$cache/通古依赖"
    HF_HUB_OFFLINE = '1'
    TRANSFORMERS_OFFLINE = '1'
    HF_HUB_DISABLE_PROGRESS_BARS = '1'
    PYTHONUTF8 = '1'
    PYTHONDONTWRITEBYTECODE = '1'
    TOKENIZERS_PARALLELISM = 'false'
}
try {
    foreach ($key in $settings.Keys) {
        $environment[$key] = [Environment]::GetEnvironmentVariable($key)
        [Environment]::SetEnvironmentVariable($key, $settings[$key])
    }
    $options = @('--batch', "$Batch", '--first') + $First
    if ($SeedOnly) { $options += '--seed' }
    $out = Join-Path $cache '逐页校对/复读'
    New-Item -ItemType Directory -Force -Path $out | Out-Null
    & $program -B -X utf8 -u "$PSScriptRoot/全书复读.py" @options |
        Tee-Object -FilePath (Join-Path $out '复读.log') -Append
    if ($LASTEXITCODE -ne 0) { throw "复读异常退出，代码 $LASTEXITCODE" }
}
finally {
    foreach ($key in $environment.Keys) {
        [Environment]::SetEnvironmentVariable($key, $environment[$key])
    }
}
