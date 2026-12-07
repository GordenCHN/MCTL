# SignPath 免费签名（开源项目）

> SignPath Foundation 为开源项目提供**免费**代码签名：证书由他们签发、私钥在 HSM 里，
> 签名后的发布者显示为 **SignPath Foundation**。SmartScreen 认这张证书，用户安装/启动不再被拦。
> 官方说明：<https://signpath.org/>

## 能签什么、不能签什么

| 文件 | 能不能签 | 说明 |
|---|---|---|
| `build/out/MCTL.exe`（启动器，35 KB） | ✅ | **最关键**：用户双击的就是它 |
| `build/out/uninstall.exe`（38 KB） | ✅ | 卸载器 |
| `build/out/installer.exe`（空壳，50 KB） | ✅ | 只是安装器外壳 |
| `dist/MCTL-Setup-*.exe`（2.5 GB 带 payload） | ❌ | 超过上传/CI 限制，且附加 payload 会破坏签名 |
| `.cmd` / `.bat` 脚本 | ❌ | 脚本格式不支持 Authenticode 签名 |

结论：**便携包只要把启动器签了**，用户双击 `MCTL.exe` 就不会再触发 SmartScreen；
安装包（`Setup.exe`）要么以后买证书，要么改成 MSIX 上商店。

## 申请材料（模板）

在 <https://signpath.org/apply> 填写，英文即可：

```
Project name: MCTL
Repository: https://github.com/<your-name>/MCTL
License: MIT
Homepage: (optional)
Description:
  MCTL is a local, offline localization tool for Minecraft mods, resource packs
  and shader packs. It uses a bundled llama.cpp runtime and the Tencent Hunyuan
  Hy-MT model to translate en_us.json/en_us.lang into Chinese, entirely on-device.
Build:
  Windows GitHub Actions runner. Binaries are built from source with the
  .NET Framework csc.exe:
    - build/launcher.cs   -> MCTL.exe
    - build/uninstaller.cs-> uninstall.exe
    - build/installer.cs  -> installer.exe
  Artifacts are uploaded with actions/upload-artifact.
Maintainer: <your name / GitHub handle>
Contact: <email>
```

审核期通常数周；期间可以正常开源、收 issue，不影响开发。

## 通过后的配置（SignPath.io）

1. **Organization**：创建或加入（拿到 `organization-id`，形如 UUID）。
2. **Project**：slug 例如 `mctl`。
3. **Artifact Configuration**（决定签哪些文件）——用向导创建，大概长这样：

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <zip-file>
    <pe-file path="MCTL.exe"       product-name="MCTL" file-version="1.0.0.0" />
    <pe-file path="uninstall.exe"  product-name="MCTL Uninstaller" file-version="1.0.0.0" />
    <pe-file path="installer.exe"  product-name="MCTL Setup" file-version="1.0.0.0" />
  </zip-file>
</artifact-configuration>
```

（实际语法以 SignPath 控制台生成的为准，向导会给出可用模板。）

4. **Signing Policy**：例如 `release-signing`，可限制只有打 tag / 手动触发才允许签。
5. **API Token**：`Settings → API Tokens` 创建，填进 GitHub 仓库
   `Settings → Secrets and variables → Actions → New repository secret`：
   - `SIGNPATH_API_TOKEN`
   - `SIGNPATH_ORG_ID`

## CI 接入（模板）

在 `.github/workflows/build.yml` 的构建步骤之后追加：

```yaml
      - name: Upload unsigned artifact
        id: upload
        uses: actions/upload-artifact@v4
        with:
          name: unsigned
          path: build/out/*.exe

      - name: Submit signing request to SignPath
        uses: signpath/github-action-submit-signing-request@v1
        with:
          api-token: ${{ secrets.SIGNPATH_API_TOKEN }}
          organization-id: ${{ secrets.SIGNPATH_ORG_ID }}
          project-slug: mctl
          signing-policy-slug: release-signing
          artifact-configuration-slug: mctl-exes
          github-artifact-id: ${{ steps.upload.outputs.artifact-id }}
          wait-for-completion: true
          output-artifact-directory: signed
```

> 输入项名称以 SignPath 官方 action 文档为准：
> <https://github.com/SignPath/github-action-submit-signing-request>

签名完成后，`signed/` 里就是带签名的 exe。校验：

```powershell
Get-AuthenticodeSignature .\signed\MCTL.exe | Format-List Status, SignerCertificate
# Status 应为 Valid，签名者应为 SignPath Foundation
```

## 把签名后的 exe 放进便携包

```powershell
# 1) 用签名版替换构建目录里的 exe
Copy-Item .\signed\MCTL.exe        build\out\MCTL.exe        -Force
Copy-Item .\signed\uninstall.exe   build\out\uninstall.exe   -Force
# 2) 重新打包（zip 里的签名 exe 就是最终发布物）
python build\pack_portable.py          # 完整包（含模型）
python build\pack_portable.py --no-model  # 轻量包（首次运行下载模型）
```

## 签名与打包的先后顺序（重要）

| 产物 | 正确顺序 | 说明 |
|---|---|---|
| 便携 ZIP（含/不含模型） | 先签 `build/out/MCTL.exe` → 再 `pack_portable.py` | 反过来（先打包）必须**重新打包**，否则包里的 exe 还是未签名版 |
| 安装包 `Setup.exe` | 先签 payload 里的 exe → `pack.py` → 最后签 `dist/MCTL-Setup-*.exe` | 安装器从尾部向前扫描索引，签名追加的证书表不影响解析 |
| `MCTL.exe` 单独文件 | 直接签即可 | `dist/released/MCTL.exe` 就是启动器本体，供检查/签名用 |

补充：

- **ZIP 本身不能签名**，也不需要——SmartScreen 只看用户双击的 exe；
- 如果证书晚于打包才拿到：签完 `build/out/*.exe` 后**重新跑一次打包**（约 30 秒），
  不能只把签名贴到 zip 上；
- 安装包如果先打包后签名：签 `Setup.exe` 是可以的（尾部扫描），但包内 exe 仍是未签名版，
  需要重新 `pack.py` 才能让包内也带签名。

## 常见问题

**签名后 SmartScreen 还弹？**
- 确认签的是**用户双击的那个文件**（`MCTL.exe`），不是压缩包；
- 首次发布可能仍有一次提示（声誉从零开始），几十次下载后会消失；
- 压缩包本身的“网络标记”提示与签名无关，仍需用户解除锁定或点“运行”。

**发布者显示成 SignPath Foundation，不是我？**
这是免费通道的代价：证书归 SignPath，他们替你背书。想显示自己的名字只能买 OV/EV 证书。

**能签 2.5 GB 的安装包吗？**
不能：超出上传限制，且 payload 是在签名后附加的。要么只签启动器（推荐），要么改用 MSIX 上商店。
