# 开源发布流程（MCTL）

目标：代码开源到 GitHub → 拿到**免费**代码签名（SignPath）→ 发布可下载版本。
下面按顺序做，每一步都有可复制的命令。

---

## 阶段 0：清理仓库（最重要，先做）

### 0.1 确认这些**不进**仓库

| 内容 | 原因 | 处理 |
|---|---|---|
| `models/`（1.8 GB 模型） | 体积、模型许可 | `.gitignore` 已排除 |
| `runtime/`（llama.cpp 800 MB） | 体积 | 排除，README 说明获取方式 |
| `dist/`（安装包/zip，>10 GB） | 体积 | 排除 |
| `data/cache.json`、`data/user_glossary.json` | 个人翻译缓存/术语 | 排除 |
| `config.json` | 含本机绝对路径 | 排除，提供 `config.example.json` |
| `.screenshots/`、`build/out/` | 开发产物 | 排除 |
| `*.pfx` / `*.cer` | 私钥泄露 = 灾难 | 排除，永不入库 |

`.gitignore` 已经写好，直接可用。提交前务必自己再 `git status` 看一遍。

### 0.2 确认模型许可

混元 Hy-MT 模型页标注的许可证是 **Apache-2.0**（以官方页面为准），允许再分发：

- 可以随包分发 → 便携包里能带模型；
- 仓库仍然不提交权重（1.8 GB），只放 Release 附件或首次运行下载；
- 即使允许再分发，也建议在 README 注明模型来源与许可证。

### 0.3 选择许可证

已放 `LICENSE`（MIT）。SignPath / 开源社区都认 MIT。
如果你想用 GPL-3.0，替换 `LICENSE` 并在 README 注明即可。

---

## 一键发布（推荐）

`dist/MCTL-1.0.0-source.zip` 是只包含开源源码的包（73 个文件、约 0.7 MB，
不含模型/运行时/缓存/证书）。解压后：

```powershell
# 前置：git；推荐再装 GitHub CLI（winget install GitHub.cli）并 gh auth login
.\tools\publish.ps1 -Repo MCTL
```

脚本会：

1. 检查 `.gitignore` 是否生效，**发现 models/ runtime/ dist/ data/ *.gguf *.pfx 就中止**；
2. `git init -b main` → `git add -A` → 首次提交（仓库超过 50 MB 也会中止）；
3. 有 `gh` 时执行 `gh repo create --public --source . --push`，并加 topics；
   没有 `gh` 时打印手动创建仓库后的两条命令。

> 认证由 git / gh 自己完成，脚本不读取也不保存你的密码或 token。

---

## 阶段 1：本地初始化并首次提交

> 本机目前没有 `git`。先装 [Git for Windows](https://git-scm.com/download/win)（或 GitHub Desktop）。

```powershell
cd "E:\Trae CN\trae_projects\MCTL"

# 1) 初始化（新仓库，main 分支）
git init -b main

# 2) 关键：确认没有大文件/个人数据被加入
git add .
git status --short            # 只应看到代码、build/ 源码、docs/、README 等
git ls-files | Select-String -Pattern "models/|runtime/|dist/|\.gguf|\.pfx|data/"   # 应为空

# 3) 看下仓库体积（应在几 MB 以内）
git count-objects -vH

# 4) 首次提交
git commit -m "Initial commit: MCTL - 本地离线 Minecraft 模组汉化工具"
```

如果 `git status` 里出现了模型/安装包，说明 `.gitignore` 没生效（检查文件名大小写、是否已被 add）：
`git rm --cached -r models runtime dist` 后再提交。

---

## 阶段 2：创建 GitHub 仓库并推送

1. GitHub → **New repository**：
   - 名称：`MCTL`（或 `mctl`）
   - **Public**
   - **不要**勾选 “Add a README / .gitignore / license”（我们本地已有）
2. 推送：

```powershell
git remote add origin https://github.com/<你的用户名>/MCTL.git
git push -u origin main
```

3. 仓库设置建议：
   - `Settings → General → Features`：开启 Issues、Discussions（可选）；
   - `Settings → Branches`：给 `main` 加保护（PR 才能合并）；
   - 加 `Topics`：`minecraft` `mod` `translation` `pyside6` `llm`。

---

## 阶段 3：发第一个 Release（注意 2 GB 限制）

**GitHub Release 单个附件上限 2 GiB**，而现在的便携包是 2.53 GB，**放不上去**。三个方案：

### 方案 A：拆分包（改分布方式，不推荐）

用 7-Zip 分卷（1.9 GB/卷），用户需要 7-Zip 合并解压：

```powershell
& "C:\Program Files\7-Zip\7z.exe" a -v1900m -mx=1 MCTL-1.0.0.7z .\MCTL\
```

### 方案 B（推荐）：程序包 + 首次运行自动下载模型

- Release 放 `MCTL-1.0.0-win64.zip`（**不含模型**，约 700 MB~1 GB，< 2 GiB 限制）；
- 程序首次启动会弹下载框，默认走 **hf-mirror 国内镜像**，失败自动换官方；
  也支持自定义 URL，4 段并发 + 断点续传 + SHA256 校验（`app/core/downloader.py`）；
- 好处：符合 GitHub 限制、更新包小、模型许可与程序许可解耦、
  SmartScreen 声誉集中在小的启动器上。

### 方案 C：GitHub 只放源码，成品放网盘

Release 里只放 `Source code` 和几个小工具（签名的启动器 exe），完整包放网盘/官网，附 SHA256。

> 建议 B（长期）+ 现阶段 C（过渡）：先在 Releases 放源码与小工具，完整包用网盘分发。

---

## 阶段 4：申请 SignPath（免费签名）

前提：**公开仓库 + OSI 许可证 + 从仓库 CI 构建二进制**。

1. 打开 <https://signpath.org/apply>，填写：
   - 项目名：`MCTL`
   - 仓库：`https://github.com/<你>/MCTL`
   - 许可证：MIT
   - 构建：GitHub Actions（Windows）编译 `build/launcher.cs` 等
   - 维护者信息 / 联系方式
2. 审核通常需要数周，期间可以正常开源、收 issue。
3. 通过后登录 SignPath.io：
   - 创建 Organization / Project（slug 例如 `mctl`）；
   - 创建 **Artifact Configuration**（要签哪些文件、什么条件）；
   - 创建 **Signing Policy**（如 `release-signing`，要求 tag）；
   - 复制 **API Token**，加到 GitHub 仓库 Secrets：`SIGNPATH_API_TOKEN`。
4. CI 里接入签名（模板见 [SIGNPATH.md](SIGNPATH.md)）。

> ⚠️ 现实限制：SignPath 签的是 CI 产出的**小文件**。
> 2.5 GB 的安装包不可能走这条链路，所以**便携包里的 `MCTL.exe` 才是关键**：
> 用户双击的是它，它被签名 + 有声誉后，SmartScreen 就不会再拦。
> （安装包 `Setup.exe` 如果也要签，只能等以后买证书，或改成 MSIX 上商店。）

---

## 阶段 5：CI 构建

仓库里已有 `.github/workflows/build.yml`：

- 在 Windows runner 上 `compileall` + 离屏导入自检；
- 用系统自带 `csc.exe` 编译 `MCTL.exe` / `uninstall.exe` / `installer.exe`；
- 上传 artifact（几十 KB），供 SignPath 签名。

首次 push 后到 **Actions** 页面确认绿灯。

---

## 阶段 6：发布新版本

```powershell
# 版本号同步：main.py 窗口标题、build/pack*.py 里的 1.0.0、README 徽章
git tag v1.0.0
git push origin v1.0.0
```

Release 说明写：变更、校验值（SHA256）、已知问题。
签名后的 exe 由 CI artifact 或 SignPath 下载页取回，替换进包后再上传。

---

## 检查清单

- [ ] `.gitignore` 生效，`git status` 没有 models/runtime/dist/data/config
- [ ] `LICENSE` 存在（MIT），README 注明第三方许可
- [ ] README 有截图、快速开始、构建方式、模型获取说明
- [ ] 首次提交体积 < 10 MB
- [ ] GitHub 仓库为 Public，Description/Topics 填好
- [ ] Release 附件 < 2 GiB（否则拆分或去模型）
- [ ] SignPath 申请已提交（仓库 URL、许可证、CI 构建信息）
- [ ] GitHub Actions 绿灯，artifact 有 3 个 exe
- [ ] 下载页写明：先解除压缩包锁定再解压；未签名版的 SmartScreen 处理方式
