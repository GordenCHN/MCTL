# 上架 Microsoft Store（MCTL 版）

## 两条路线

| | **MSIX（推荐）** | **EXE 安装包** |
|---|---|---|
| 商店支持 | 支持 | 2021-06 起支持 |
| 签名 | **微软免费重签**，不需要自备证书 | **必须自备 CA 代码签名证书**（商店不重签） |
| 托管 | 微软 CDN 免费托管 | 要自己提供公开下载 URL（2.5 GB 流量自付） |
| 更新 | MSIX 自动更新 | 用户手动下载新安装包 |
| 大小限制 | 25 GB / 包 | 无硬性限制，但需离线安装 |
| 改动量 | 需要重新打包成 MSIX | 现有安装器 + 证书 + 一个下载地址 |
| 审核 | 相同 | 相同 |

> 结论：想省证书钱、省带宽、要自动更新 → 走 MSIX；想改动最小且已有证书 → 走 EXE。

## 一、注册开发者账号（个人免费）

1. 打开 <https://storedeveloper.microsoft.com>，用个人 Microsoft 账号登录；
2. 选择 **Individual**（个人），无需信用卡（2025-09 起全球免费）；
3. 身份验证：拍摄政府签发的身份证件 + 自拍；
4. 验证通过后自动进入 Partner Center，「注册到提交」通常几分钟。

> 公司账号仍是 $99 一次性；个人账号免费但发布者显示为个人姓名。

## 二、创建应用、预留名称

Partner Center → **应用和游戏** → **新建产品** → 预留名称（如 `MCTL 模组汉化工具`）。

预留后进入 **产品管理 → 应用标识**，记下两项，稍后填进清单：

- **包/标识名称**（Package/Identity Name），形如 `12345GorDen.MCTL`
- **发布者**（Publisher），形如 `CN=1A2B3C4D-....`

## 三、打包 MSIX

前提：装 **Windows SDK**（含 `makeappx.exe`，<https://aka.ms/windowsappsdk>）。

```powershell
# 1. 生成图标素材（已生成过可跳过）
python build\msix\make_assets.py

# 2. 把安装目录当作 Source（可先用安装包静默装到临时目录）
.\build\msix\make_msix.ps1 `
    -Source .\.build\stage `
    -Version 1.0.0.0 `
    -IdentityName "12345GorDen.MCTL" `
    -Publisher "CN=1A2B3C4D-...." `
    -PublisherName "GorDen" `
    -DisplayName "MCTL 模组汉化工具"
```

脚本会：硬链接建工作副本（不复制 2.9 GB）→ 剔除 `uninstall.exe` / `install_info.txt`
→ 写入 `AppxManifest.xml` 与 `Assets` → 调 `makeappx pack` 输出
`dist\MCTL-1.0.0.0-x64.msix`。

本地侧载测试（可选）：需要开启「开发者模式」，并用自签名证书签 MSIX 后
`Add-AppxPackage` 安装；提交商店则**不需要**签名。

## 四、提交审核

1. **包**：上传 `.msix`（2.9 GB，远低于 25 GB 上限）；
2. **商店列表**：名称、简介、至少 1 张截图（1300×825 即可）、分类（工具）、
   支持链接、**隐私政策 URL**（即使不收集数据也要给一个页面说明）；
3. **年龄分级**：IARC 问卷（工具类通常 3+）；
4. **定价与可用性**：免费、全部市场；
5. **提交** → 认证（一般 24~48 小时）→ 通过后自动上架。

商店会用微软证书重签 MSIX 并托管下载，用户安装时**不会**出现 SmartScreen 提示。

## 五、MCTL 上架前必须处理的事

1. **可写目录**：MSIX 安装目录（`C:\Program Files\WindowsApps\...`）只读。
   现在 `config.json`、`data\`、`output\` 都写在程序目录，靠 MSIX 文件虚拟化能跑，
   但用户会找不到输出文件。上架前应改成：
   - 配置/缓存：`%LOCALAPPDATA%\MCTL\`
   - 默认输出：`%USERPROFILE%\Documents\MCTL\output\`
2. **没有 NVIDIA 显卡的机器**：认证测试机通常在虚拟机里跑。llama.cpp 会自动退到
   CPU（很慢但能出结果），需要实测确认 1.8B 模型在 8 GB 内存的虚拟机上能完成一次翻译，
   否则容易被判「应用无法正常工作」。
3. **商标**：商店元数据里不要出现 `Minecraft`（微软商标），
   用「沙盒游戏模组汉化」「Minecraft 风格」都可能被拒；改成中性描述。
4. **许可证**：
   - 混元 Hy-MT 模型：确认其社区许可允许再分发/商用，并在应用内附许可说明；
   - PySide6 / Qt：LGPL，需附许可证文本与可替换 Qt 库的说明；
   - llama.cpp：MIT，附 LICENSE。
5. **杀软误报**：未签名时期容易误报，签名/上架后显著改善；必要时
   <https://www.microsoft.com/en-us/wdsi/filesubmission> 提交。

## 六、时间与成本

| 项目 | 成本 |
|---|---|
| 个人开发者账号 | 免费（需身份证件验证） |
| MSIX 签名与托管 | 免费（微软） |
| 认证时间 | 24~48 小时 |
| 首次准备 | 1~2 天（含上面第 5 节的改造） |

## 七、并行渠道（可选）

- **winget**：向 `microsoft/winget-pkgs` 提 PR，只需安装包 URL + SHA256 + 静默参数（`/S`）；
- **Chocolatey / Scoop**：社区维护，适合开发者用户；
- 自己的下载页 + 已签名安装包。

商店之外的分发仍然建议签名，否则 SmartScreen 提示会一直存在
（详见 `build/BUILD.md` 的「代码签名与 SmartScreen」）。
