<#
.SYNOPSIS
    一键把 MCTL 发布到你的 GitHub 账号（需要本机已安装 git；推荐再装 GitHub CLI）。

.DESCRIPTION
    1. 检查 .gitignore 是否生效（防止把模型/运行时/证书/个人数据传上去）
    2. git init（如果需要）→ git add → git commit
    3. 有 gh 时自动 `gh repo create --public --source . --push`；
       没有 gh 时打印手动命令。
    脚本不会读取、也不会保存你的密码或 token，认证由 git / gh 自己完成。

.EXAMPLE
    .\tools\publish.ps1 -Repo MCTL

.EXAMPLE
    .\tools\publish.ps1 -Repo MCTL -User your-github-name -Description "MCTL 本地离线 Minecraft 汉化工具"
#>
param(
    [string]$Repo = "MCTL",
    [string]$Branch = "main",
    [string]$User = "",
    [string]$Description = "本地离线的 Minecraft 模组 / 光影包汉化工具",
    [switch]$Private
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

# ---------- 0. 环境检查 ----------
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Fail "未安装 git。先装 Git for Windows：https://git-scm.com/download/win"
}

# ---------- 1. 初始化 ----------
if (-not (Test-Path ".git")) {
    Write-Host "初始化仓库（$Branch）…"
    git init -b $Branch | Out-Null
    if ($LASTEXITCODE -ne 0) { git init | Out-Null; git checkout -b $Branch | Out-Null }
}

# ---------- 2. 安全检查：不能提交大文件/敏感文件 ----------
git add -A
$tracked = git ls-files --cached
$bad = $tracked | Select-String -Pattern '^(models|runtime|dist|data|output|\.build|\.screenshots)/|\.gguf$|\.pfx$|\.cer$|^config\.json$'
if ($bad) {
    Write-Host "以下文件不应该进入仓库：" -ForegroundColor Red
    $bad | ForEach-Object { Write-Host ("  " + $_.Line) -ForegroundColor Red }
    Fail "已中止。请确认 .gitignore 后再运行。"
}

$size = 0
foreach ($f in $tracked) {
    if (Test-Path $f) { $size += (Get-Item $f).Length }
}
Write-Host ("待提交 {0} 个文件，合计 {1:N2} MB" -f $tracked.Count, ($size / 1MB))
if ($size -gt 50MB) { Fail "仓库超过 50 MB，先检查是否混入了大文件。" }

# ---------- 3. 提交 ----------
if (-not (git diff --cached --quiet 2>$null)) {
    git commit -m "Initial commit: MCTL - 本地离线 Minecraft 汉化工具" | Out-Null
    Write-Host "已提交。" -ForegroundColor Green
} elseif (-not (git rev-parse --verify HEAD 2>$null)) {
    git commit --allow-empty -m "Initial commit" | Out-Null
} else {
    Write-Host "没有新的改动需要提交。"
}

# ---------- 4. 推送 ----------
$remote = git remote get-url origin 2>$null
if ($remote) {
    Write-Host "推送到已有 remote：$remote"
    git push -u origin $Branch
    exit
}

if (Get-Command gh -ErrorAction SilentlyContinue) {
    $target = if ($User) { "$User/$Repo" } else { $Repo }
    $vis = if ($Private) { "--private" } else { "--public" }
    Write-Host "用 GitHub CLI 创建仓库并推送：$target"
    gh repo create $target $vis --source . --remote origin --push --description $Description
    if ($LASTEXITCODE -ne 0) { Fail "gh repo create 失败（可能未登录：先运行 gh auth login）" }
    gh repo edit --add-topic minecraft,translation,llm,pyside6 2>$null | Out-Null
    Write-Host "完成：https://github.com/$target" -ForegroundColor Green
} else {
    Write-Host "未检测到 GitHub CLI（gh）。两种方式任选：" -ForegroundColor Yellow
    Write-Host "  A. 装 gh：winget install GitHub.cli 然后 gh auth login，再重跑本脚本"
    Write-Host "  B. 浏览器手动创建空仓库（不要勾 README），然后执行："
    Write-Host "       git remote add origin https://github.com/<你的用户名>/$Repo.git"
    Write-Host "       git push -u origin $Branch"
    exit 1
}
