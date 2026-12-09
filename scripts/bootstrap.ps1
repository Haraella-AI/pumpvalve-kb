#requires -Version 5.1
<#
.SYNOPSIS
    安装 pumpvalve-kb 的 Python 环境（.venv）。

.DESCRIPTION
    light     检索(BM25) + 计算 + MCP 服务，约 60–90 MB（默认）
    full      + bge-m3 语义检索（torch CPU + 模型），约 3 GB
    pipeline  建库依赖（lxml / pypdf / Pillow），MinerU 需单独装
    dev       full + pipeline，跑测试与重建索引用

    优先用 uv（快一个数量级），没有则用 python -m venv + pip。
    本机没有可用 Python 但有 uv 时，由 uv 下载托管的 CPython。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Tier full
    powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Recreate
#>
[CmdletBinding()]
param(
    [ValidateSet('light', 'full', 'pipeline', 'dev')]
    [string]$Tier = 'light',
    [string]$Python = '',
    [switch]$Recreate,
    [switch]$SkipCheck
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root '.venv'
$Vpy = Join-Path $Venv 'Scripts\python.exe'
$Req = Join-Path $Root "requirements\$Tier.txt"

# 中文 Windows 默认 GBK，Python 打不出 "→" 这类字符会直接抛 UnicodeEncodeError
$env:PYTHONIOENCODING = 'utf-8'
try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false) } catch { }

function Fail([string]$msg) {
    Write-Host "[x] $msg" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $Req)) { Fail "缺少依赖清单 $Req" }

$uv = Get-Command uv -ErrorAction SilentlyContinue

# ---------------------------------------------------------------- 找 Python
# Windows 的 python.exe 可能只是应用商店占位符，必须实际跑一次才算数
$Candidates = @()
if ($Python) {
    if (-not (Test-Path $Python)) { Fail "指定的 Python 不存在：$Python" }
    $Candidates += , @($Python, @())
}
else {
    $c = Get-Command python -ErrorAction SilentlyContinue
    if ($c) { $Candidates += , @($c.Source, @()) }
    $c = Get-Command py -ErrorAction SilentlyContinue
    if ($c) { $Candidates += , @($c.Source, @('-3')) }
}

$PyExe = $null
$PyPrefix = @()
$prevEAP = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
foreach ($cand in $Candidates) {
    $exe = $cand[0]
    $pre = $cand[1]
    $LASTEXITCODE = 0
    & $exe @pre -c 'import sys' 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) { $PyExe = $exe; $PyPrefix = $pre; break }
}
$ErrorActionPreference = $prevEAP

if (-not $PyExe -and -not $uv) {
    Fail '找不到可用的 Python 3.10+，也没有 uv。装 Python 或用 -Python 指定解释器路径。'
}

# ---------------------------------------------------------------- 建虚拟环境
if ($Recreate -and (Test-Path $Venv)) {
    Write-Host "移除旧环境：$Venv"
    Remove-Item -Recurse -Force $Venv
}

if (-not (Test-Path $Vpy)) {
    if ($uv) {
        if ($PyExe) {
            Write-Host "创建虚拟环境：$Venv（$PyExe）"
            & $uv.Source venv --python $PyExe $Venv
        }
        else {
            Write-Host '本机没有可用 Python，由 uv 下载托管的 CPython 3.12'
            & $uv.Source venv --python 3.12 $Venv
        }
    }
    else {
        Write-Host "创建虚拟环境：$Venv（$PyExe）"
        & $PyExe @PyPrefix -m venv $Venv
    }
    if (-not (Test-Path $Vpy)) { Fail '创建虚拟环境失败。' }
}
else {
    Write-Host "复用已有环境：$Venv"
}

$ver = & $Vpy -c "import sys; print('%d.%d.%d' % sys.version_info[:3])"
$okVer = & $Vpy -c "import sys; print(1 if sys.version_info >= (3, 10) else 0)"
if ("$okVer".Trim() -ne '1') { Fail "需要 Python >= 3.10，当前 $ver" }

# ---------------------------------------------------------------- 装依赖
Write-Host "安装 $Tier 依赖（$Req）"
$torchArgs = @()
if ($Tier -in @('full', 'dev')) { $torchArgs = @('--torch-backend', 'cpu') }

if ($uv) {
    & $uv.Source pip install --python $Vpy -r $Req @torchArgs
}
else {
    & $Vpy -m pip install --upgrade pip --quiet
    # --extra-index-url 不改变 pip 的择优规则，full/dev 仍可能装上 PyPI 的 CUDA 版；
    # 与 Dockerfile 一样先把 CPU torch 单独装好，再装其余依赖。
    if ($Tier -in @('full', 'dev')) {
        $torchLine = Get-Content (Join-Path $Root 'requirements\full.txt') |
            Where-Object { $_ -match '^torch==' } | Select-Object -First 1
        if ($torchLine) {
            $torchVer = $torchLine -replace '^torch==', ''
            & $Vpy -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==$torchVer"
            if ($LASTEXITCODE -ne 0) {
                Write-Host '!! CPU 轮子不可用，回退 PyPI（会带 CUDA 依赖）' -ForegroundColor Yellow
            }
        }
    }
    & $Vpy -m pip install -r $Req
}
if ($LASTEXITCODE -ne 0) { Fail '依赖安装失败。检查网络或代理（uv 可设 UV_CACHE_DIR / UV_INDEX_URL）。' }

# ---------------------------------------------------------------- 记录
$mark = [ordered]@{
    tier         = $Tier
    created      = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
    python       = "$ver"
    uv           = if ($uv) { (& $uv.Source --version) -join '' } else { '' }
    requirements = "requirements/$Tier.txt"
}
$mark | ConvertTo-Json | Set-Content -Path (Join-Path $Venv 'bootstrap.json') -Encoding UTF8

# ---------------------------------------------------------------- 索引
# data/index 是构建产物，不进版本库；clone 下来没有它，服务能起但第一次检索就报缺索引。
# 与 bootstrap.sh 保持一致：平铺布局与分书布局都算“已有索引”。
$IndexRoot = Join-Path $Root 'data\index'
$HasIndex = (Test-Path (Join-Path $IndexRoot 'bm25.pkl')) -or
    [bool](Get-ChildItem -Path $IndexRoot -Filter bm25.pkl -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1)
$HasChunks = [bool](Get-ChildItem -Path (Join-Path $Root 'books') -Filter chunks.jsonl -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1)
if (-not $HasIndex -and $HasChunks) {
    Write-Host '未找到索引，先建词法索引（BM25，约 4 秒）…'
    Push-Location $Root
    try {
        & $Vpy -m pipeline.run --stages index --bm25-only
        if ($LASTEXITCODE -ne 0) { Fail '建索引失败。' }
    }
    finally { Pop-Location }
    if ($Tier -in @('full', 'dev')) {
        Write-Host "提示：全装还要建向量索引：$Vpy -m pipeline.run --stages index"
    }
}

Write-Host ''
if (-not $SkipCheck) {
    & $Vpy (Join-Path $Root 'scripts\check_env.py')
    $code = $LASTEXITCODE
}
else { $code = 0 }

Write-Host ''
Write-Host '解释器：' -NoNewline
Write-Host $Vpy -ForegroundColor Cyan
switch ($Tier) {
    'light' { Write-Host '下一步：python -m server.pump.server --check   （检索走 BM25）' }
    'full' { Write-Host '下一步：python -m server.pump.server --check   （首次检索会加载 bge-m3）' }
    'pipeline' { Write-Host '下一步：python -m pipeline.run --list   （MinerU 另行安装）' }
    'dev' { Write-Host '下一步：python tests\test_compute.py' }
}
exit $code
