# 贡献指南

## 开发环境

- Windows 10/11 x64
- Python 3.12+，`pip install -r requirements.txt pillow`
- 模型与推理引擎不入库：把 `*.gguf` 放进 `models\`，llama.cpp 放进 `runtime\`（缺失时程序会自动尝试下载引擎）

```powershell
python main.py          # 启动
python -m compileall -q app main.py
```

CI 会跑离屏导入自检，可以本地复现：

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python .github\smoke_import.py
```

## 提交 PR

1. 从 `main` 切分支：`git checkout -b fix/xxx`；
2. 保持改动聚焦，一次 PR 只做一件事；
3. 不要提交 `models/`、`runtime/`、`dist/`、`config.json`、`data/`（已在 `.gitignore` 中）；
4. 改动 UI 的话，附一张 `docs/images/` 风格的截图；
5. PR 描述写清：改了什么、为什么、怎么验证。

## 代码风格

- Python：4 空格缩进，模块内导入用相对路径（`from . import theme`）；
- UI 文案用中文，注释用中文；
- 新增设置项要同时加进 `app/core/config.py` 的 `DEFAULTS` 和设置页。

## 打包

打包相关改动请先读 [build/BUILD.md](build/BUILD.md)，并在本地验证：

```powershell
python build\pack_portable.py
```
