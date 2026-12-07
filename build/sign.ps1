<#
.SYNOPSIS
    用代码签名证书给 MCTL 安装包签名（解决 SmartScreen 提示的唯一根治手段）。

.DESCRIPTION
    安装包内的 MCTL.exe / uninstall.exe 与最终安装包都要签名，顺序不能反：
      1) .\build\sign.ps1 -Pfx D:\mctl.pfx -Password *** -Stage payload
      2) python build\pack.py
      3) .\build\sign.ps1 -Pfx D:\mctl.pfx -Password *** -Stage final

    注意：证书必须来自公共 CA（DigiCert / Sectigo / SSL.com 等），
    自签名证书对 SmartScreen 无效。EV 证书可立即获得信任；
    OV 证书需要累积下载声誉（通常几周、数百次安装后提示消失）。

.PARAMETER Stage
    payload = 只签安装包内部的两个 exe
    final   = 只签 dist 目录下的安装包
    all     = 两者都签（默认；注意此时 final 会签当前已有的 dist 安装包）

.EXAMPLE
    .\build\sign.ps1 -Pfx D:\mctl.pfx -Password "p@ss" -Stage payload
#>
param(
    [Parameter(Mandatory = $true)][string]$Pfx,
    [Parameter(Mandatory = $true)][string]$Password,
    [ValidateSet("payload", "final", "all")][string]$Stage = "all",
    [string]$TimestampServer = "http://timestamp.digicert.com",
    [string]$Description = "MCTL 本地离线 Minecraft 汉化工具"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path $Pfx)) { throw "找不到证书文件：$Pfx" }

function Find-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @("$env:ProgramFiles(x86)\Windows Kits\10\bin",
               "$env:ProgramFiles\Windows Kits\10\bin") | Where-Object { $_ -and (Test-Path $_) }
    $found = foreach ($r in $roots) {
        Get-ChildItem $r -Directory -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending |
            ForEach-Object {
                $p = Join-Path $_.FullName "x64\signtool.exe"
                if (Test-Path $p) { $p }
            }
    }
    return ($found | Select-Object -First 1)
}

$signTool = Find-SignTool
if (-not $signTool) {
    Write-Host "未找到 signtool.exe（Windows SDK / VS 生成工具自带）。" -ForegroundColor Yellow
    Write-Host "将回退到 Set-AuthenticodeSignature：小文件没问题，" -ForegroundColor Yellow
    Write-Host "但签名 2.5GB 的安装包会整文件读入内存，可能较慢。" -ForegroundColor Yellow
}

function Sign-One([string]$file) {
    if (-not (Test-Path $file)) { Write-Host "跳过（不存在）：$file" -ForegroundColor DarkGray; return }
    Write-Host "签名：$file"
    if ($signTool) {
        & $signTool sign /fd SHA256 /f "$Pfx" /p "$Password" /tr "$TimestampServer" /td SHA256 /d "$Description" "$file"
        if ($LASTEXITCODE -ne 0) { throw "签名失败：$file（错误码 $LASTEXITCODE）" }
    } else {
        $sec = ConvertTo-SecureString $Password -AsPlainText -Force
        $cert = Get-PfxCertificate -FilePath $Pfx -Password $sec
        $res = Set-AuthenticodeSignature -FilePath $file -Certificate $cert `
            -TimestampServer $TimestampServer -HashAlgorithm SHA256
        if ($res.Status -ne "Valid") { throw "签名失败：$file -> $($res.StatusMessage)" }
    }
    $v = Get-AuthenticodeSignature $file
    if ($v.Status -ne "Valid") { throw "签名校验失败：$file -> $($v.Status)" }
    Write-Host "  已签名，状态：$($v.Status)  签名者：$($v.SignerCertificate.Subject)" -ForegroundColor Green
}

if ($Stage -in @("payload", "all")) {
    Write-Host "== 1/2 签名安装包内的可执行文件 ==" -ForegroundColor Cyan
    Sign-One (Join-Path $root "build\out\MCTL.exe")
    Sign-One (Join-Path $root "build\out\uninstall.exe")
    if ($Stage -eq "payload") {
        Write-Host "下一步：python build\pack.py  然后 -Stage final" -ForegroundColor Cyan
    }
}

if ($Stage -in @("final", "all")) {
    Write-Host "== 2/2 签名最终安装包 ==" -ForegroundColor Cyan
    $installers = Get-ChildItem (Join-Path $root "dist") -Filter "MCTL-Setup-*.exe" -ErrorAction SilentlyContinue
    if (-not $installers) { throw "dist 目录下没有安装包，请先运行 python build\pack.py" }
    foreach ($i in $installers) { Sign-One $i.FullName }
}

Write-Host ""
Write-Host "完成。SmartScreen 预期：" -ForegroundColor Cyan
Write-Host "  · EV 证书：签名后立即不再提示"
Write-Host "  · OV 证书：仍需累积下载声誉（数周/数百次安装），期间可能仍提示"
Write-Host "  · 自签名证书：对 SmartScreen 无效"
Write-Host "提交误报/加速信誉：https://www.microsoft.com/en-us/wdsi/filesubmission"
