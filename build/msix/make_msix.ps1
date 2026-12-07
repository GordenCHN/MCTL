<#
.SYNOPSIS
    把 MCTL 的安装目录打成商店用 MSIX（全信任桌面应用）。

.DESCRIPTION
    前提：安装「Windows SDK」（提供 makeappx.exe）或「MSIX 打包工具」。
    Store 会在认证通过后自动用微软证书重签名，提交时无需自备代码签名证书。

    步骤：
      python build\msix\make_assets.py                 # 生成图标素材
      .\build\msix\make_msix.ps1 -Source .\.build\stage -Version 1.0.0.0 `
          -IdentityName "12345GorDen.MCTL" -Publisher "CN=你的PublisherId"

    -Source 是一个已展开的安装目录（可用 dist 里的安装包静默安装到临时目录得到），
    脚本会用硬链接建一个临时工作副本（不额外占空间），剔除 uninstall.exe /
    install_info.txt，写入 AppxManifest.xml 与 Assets，然后调用 makeappx 打包。

.PARAMETER Source
    安装后的目录（含 MCTL.exe / python / models / runtime / app）。

.PARAMETER Out
    输出文件名，默认 dist\MCTL-<Version>-x64.msix。
#>
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [string]$Version = "1.0.0.0",
    [string]$IdentityName = "MCTL.MCTL",
    [string]$Publisher = "CN=REPLACE-WITH-YOUR-PUBLISHER-ID",
    [string]$PublisherName = "GorDen",
    [string]$DisplayName = "MCTL 模组汉化工具",
    [string]$Out = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$msixDir = $PSScriptRoot
$Source = (Resolve-Path $Source).Path
if (-not (Test-Path (Join-Path $Source "MCTL.exe"))) { throw "Source 目录里没有 MCTL.exe，请指向安装后的目录" }
if (-not (Test-Path (Join-Path $msixDir "Assets\StoreLogo.png"))) {
    throw "缺少图标素材，请先运行：python build\msix\make_assets.py"
}
if (-not $Out) { $Out = Join-Path $root "dist\MCTL-$Version-x64.msix" }

function Find-MakeAppx {
    $cmd = Get-Command makeappx.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @("$env:ProgramFiles(x86)\Windows Kits\10\bin",
               "$env:ProgramFiles\Windows Kits\10\bin") | Where-Object { $_ -and (Test-Path $_) }
    $found = foreach ($r in $roots) {
        Get-ChildItem $r -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending |
            ForEach-Object {
                $p = Join-Path $_.FullName "x64\makeappx.exe"
                if (Test-Path $p) { $p }
            }
    }
    return ($found | Select-Object -First 1)
}

$makeappx = Find-MakeAppx
if (-not $makeappx) {
    throw "未找到 makeappx.exe。请安装 Windows SDK（https://aka.ms/windowsappsdk）或 MSIX Packaging Tool 后重试。"
}
Write-Host "使用 makeappx：$makeappx" -ForegroundColor Cyan

# ---- 1. 用硬链接建立工作副本（同盘、不复制数据） ----
$stage = Join-Path $root ".build\msix_stage"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null
$count = 0
Get-ChildItem $Source -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($Source.Length).TrimStart('\')
    if ($rel -in @("uninstall.exe", "install_info.txt")) { return }
    $dest = Join-Path $stage $rel
    $dir = Split-Path -Parent $dest
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    New-Item -ItemType HardLink -Path $dest -Target $_.FullName | Out-Null
    $count++
}
Write-Host "已建立 $count 个文件的硬链接工作副本"

# ---- 2. 写入清单与图标 ----
$manifest = Get-Content (Join-Path $msixDir "AppxManifest.xml") -Raw -Encoding UTF8
$manifest = $manifest.Replace("__IDENTITY_NAME__", $IdentityName)
$manifest = $manifest.Replace("__PUBLISHER__", $Publisher)
$manifest = $manifest.Replace("__PUBLISHER_NAME__", $PublisherName)
$manifest = $manifest.Replace("__VERSION__", $Version)
$manifest = $manifest.Replace("__DISPLAY_NAME__", $DisplayName)
$utf8 = New-Object System.Text.UTF8Encoding($false)   # 无 BOM，MakeAppx 更稳妥
[System.IO.File]::WriteAllText((Join-Path $stage "AppxManifest.xml"), $manifest, $utf8)
Copy-Item (Join-Path $msixDir "Assets") (Join-Path $stage "Assets") -Recurse -Force

# ---- 3. 打包 ----
$outPath = [System.IO.Path]::GetFullPath($Out)
$outDir = Split-Path -Parent $outPath
if (-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }
if (Test-Path $outPath) { Remove-Item $outPath -Force }
Write-Host "打包：$outPath"
& $makeappx pack /d $stage /p $outPath /o
if ($LASTEXITCODE -ne 0) { throw "makeappx 失败（$LASTEXITCODE）" }

$size = [math]::Round((Get-Item $outPath).Length / 1GB, 2)
Write-Host "完成：$outPath（$size GB）" -ForegroundColor Green
Write-Host "提示：提交商店无需签名；本地侧载测试需要开发者模式并用证书签名。" -ForegroundColor Yellow
Write-Host "清理工作副本：Remove-Item '$stage' -Recurse -Force"
