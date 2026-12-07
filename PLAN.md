# MCTL（Minecraft Translator）实施计划

## 项目概述

本地离线运行的 Minecraft 汉化工具，内置腾讯混元翻译模型（Hy-MT3-1.8B，GGUF Q8_0，已就位）。
支持导入**模组 jar / 光影包 zip / 整合包 / 已装资源包**进行汉化并输出可直接使用的产物。
UI 致敬 PCL2：渐变背景、圆角卡片、顶部标签导航、动效。

- 技术栈：Python 3.12 + PySide6（用户已确认）
- 推理：llama.cpp 官方预编译 `llama-server` 子进程 + OpenAI 兼容 HTTP API
- 本机硬件：RTX 5060 Laptop（CUDA 12.8+ 预编译包可 GPU 全量加载 1.8B Q8 模型）

## 目录结构

```
MCTL/
├─ main.py                  # 入口
├─ requirements.txt
├─ app/
│  ├─ ui/
│  │  ├─ theme.py           # PCL2 风格 QSS、渐变背景、配色/圆角/阴影
│  │  ├─ widgets.py         # 自绘按钮/卡片/输入框/下拉框/进度条/Toast
│  │  ├─ main_window.py     # 无边框圆角窗口 + 顶部标签导航 + 页面切换动画
│  │  └─ pages/
│  │     ├─ home.py         # 主页：引擎状态卡片、快速入口
│  │     ├─ translate.py    # 汉化页：拖放导入、任务列表、进度、输出路径
│  │     ├─ glossary.py     # 术语表编辑页
│  │     └─ settings.py     # 设置：GPU 层数/线程/批大小/输出目录/强制重翻
│  ├─ core/
│  │  ├─ engine.py          # llama-server 生命周期：检测→(自动下载)→启动→健康检查→关闭
│  │  ├─ translator.py      # 批量翻译调度（线程池）、失败回退逐条、进度回调
│  │  ├─ glossary.py        # 内置 MC 术语表 + 用户自定义词条
│  │  ├─ cache.py           # sha1(原文+目标语言)→译文缓存，断点续翻
│  │  └─ parsers/
│  │     ├─ mod_lang.py     # jar 内 assets/<modid>/lang/en_us.json 提取
│  │     ├─ shader_lang.py  # Iris en_us.lang / OptiFine en_US.lang
│  │     ├─ modpack.py      # 实例文件夹 / CurseForge zip / Modrinth .mrpack 扫描
│  │     ├─ resourcepack.py # 已装资源包扫描 + 汉化资源包生成（pack.mcmeta + zh_cn.json）
│  │     └─ formats.py      # .lang 键值解析、JSON 转义、格式校验
│  └─ assets/glossary_mc.json
├─ runtime/                 # llama.cpp llama-server.exe（自动下载 CUDA 12.8 版）
├─ models/Hy-MT3-1.8B-Q8_0.gguf
└─ output/                  # 汉化产物默认输出目录
```

## 关键设计

### 1. 推理引擎
- 首次启动检测 `runtime/llama-server.exe`，缺失时自动从 llama.cpp GitHub Releases 下载
  `win-cuda-13.5-x64` 预编译包并解压；提供手动放置入口
- 启动参数：`-ngl 99 -c 8192 -np 4 -b 1024 -ub 256 --cache-ram 0 -fa on -ctk q8_0 -ctv q8_0`，
  采样参数取 GGUF 内置推荐值（temp 0.7 / top_p 0.8 / top_k 20 / repeat penalty 1.05）
- 经 `/v1/chat/completions` 调用，聊天模板由 llama-server 按 GGUF 内置模板自动应用

#### 内存 / 显存占用（实测，RTX 5060 Laptop）
| 项目 | 优化前 | 优化后 |
|---|---|---|
| llama-server 工作集 | 2297 MB | 2 MB（空闲）~ 55 MB（翻译中） |
| llama-server 提交 | 3622 MB | 2840 MB |
| 显存（llama 部分） | ~2886 MB | ~2055 MB |
| Python 主进程 | 154 MB | 同左（无泄漏：切页/换肤/Toast 各 +0 MB） |

- `-ctk/-ctv q8_0` + `-fa on`：KV 缓存减半（1.8 GB → 0.9 GB），译文几乎无差异
- `-c 8192 -np 4`：每槽仍是 2048 上下文，总量减半；`-b/-ub` 缩小计算缓冲
- `--cache-ram 0`：关掉 llama-server 默认最多 8 GB 的上下文缓存，长时间翻译不再越来越吃内存
- 启动就绪后对 llama-server 调用 `SetProcessWorkingSetSize(-1,-1)`：权重已在显存，
  回收 mmap 的模型文件页（仅当 `ngl ≥ 90` 全量上显存时执行），实测翻译延迟 0.17s → 0.15s 无退化
- 显卡过老不支持 FlashAttention/量化 KV 时，自动回退 F16 重启一次，不会起不来
- 可选：把 `models/` 里的 Q8_0 换成 Q4_K_M（约 1.1 GB），显存/加载时间再降一档

### 2. 翻译管线
- Prompt（混元 MT 标准）：`把下面的文本翻译成简体中文，不要额外解释。`
- 批量：每请求合并约 24 条编号行；解析失败自动降级为逐条重试
- 术语保护：术语表词条以占位符包裹防破坏，译文后强制回填保证一致性
- 缓存：断点续翻，重跑只处理未完成条目；缓存文件可人工修订

#### 翻译速度（同机 800 条模组 / 453 条唯一原文，实测）
| 项目 | 优化前 | 优化后 |
|---|---|---|
| 端到端耗时 | 63.6 s | **24.5 s**（约 2.6×） |
| llama-server 请求数 | 506 | **19** |
| 术语保护 CPU | 1.48 ms/条 | **0.10 ms/条** |
| 重打包 11.5 MB jar | 0.30 s | **0.03 s** |
| 界面进度刷新 | 每条一次（数百次） | 限流 ~8 次/秒 |

- **修复编号解析**：`NUM_LINE` 缺少 `re.MULTILINE`，`finditer` 只能匹配首行，
  导致几乎每个批次都"解析失败"→ 整批退化成逐条请求（请求数 506 vs 19）。
  同时支持无序号续行，多行条目不再丢内容
- 缺行补译：只补译缺失的个别条目，不再整批重来
- 术语保护改为「单个合并正则（最长优先 + 单词边界）」，491 条术语不再逐条编译正则
- `§` 颜色码占位保护，模型不再把它吃掉/译坏（输出 104/104 条颜色码完好）
- HTTP 连接池复用（每线程 keep-alive），批量请求不再反复三次握手
- 默认参数改为 `-np 8 / -c 12288 / batch 24`：8 并发槽让 GPU 解码吞吐接近线性提升，
  显存仅比 `-np 4` 多约 0.2 GB（KV 仍是 q8_0）
- 输出 jar 使用 `compresslevel=1`，已是压缩格式（png/ogg/zip…）的条目直接 STORED
- 界面进度信号限流（0.12 s），几万条时 UI 线程不再被刷新淹没
- 运行结束时日志末尾输出总用时：`[完成] 共输出 N 个文件 · 总用时 24.5 s`
  （取消时输出 `[取消] 已停止 · 总用时 …`，统计行另有 `翻译耗时`）

#### 翻译质量（与速度一起优化后实测）
| 项目 | 优化前 | 优化后 |
|---|---|---|
| 语义评测（20 条游戏文本） | 20/20 | **20/20，错误译法 0** |
| 长条目（48 条 × 195 字符） | 44 请求 / 15.1 s / 42 条截断 | **10 请求 / 11.5 s / 0 截断** |
| 输出残留占位符 | 偶发 | **0** |
| 颜色码（§a）丢失 | 2/800 | **0/800** |
| 格式符（%s/{0}）不符 | 未校验 | **0/800（已校验）** |

- **按字符预算分批**（`batch_chars` 默认 1200）：长条目不再把每个槽 1536 token 的上下文撑爆，
  从"批量截断 → 逐条补译"变成一次到位，同时也更快
- **Minecraft 语境提示词**：明确"模组本地化、保留格式符、译名简短、动词按游戏语境"，
  修掉了 `Deals %s damage` → "向敌人出售伤害" 这类错译
- **温度 0.7 → 0.3**：译文更稳定、重试更少，实测评测同样满分且略快
- **`§` 颜色码占位保护** + 行首/换行后自动回填（模型常把它吃掉或译成 `§在`）
- **`%s` / `%1$s` / `{0}` 原样保留**：实测裸格式符保留率高于 token 化（5/5 vs 4/5），
  交由质检做数量比对，不一致只重译该条
- **译文质检门**：空译 / 无中文 / 格式符数量不符 / 英文残片 / 模型自造括号占位符 /
  多行被合并 → 仅重译出错的那一条（约 0.2% 条目触发），并在统计行显示"质检重译"次数



### 3. 文件解析与输出
- 模组 jar：提取 `en_us.json` → 翻译 → 输出**独立汉化资源包**
  （`assets/<每个命名空间>/lang/zh_cn.json` + pack.mcmeta，放入 resourcepacks 即生效）
- 光影包：`shaders/lang/en_us.lang`→`zh_CN.lang`（Iris）、`en_US.lang`→`zh_CN.lang`
  （OptiFine），其余文件原样保留输出新 zip
- 整合包：实例文件夹（mods/*.jar + resourcepacks/*.zip）、CurseForge zip（manifest）、
  Modrinth .mrpack（overrides）→ 汇总输出一个资源包 + 光影包
- 已装资源包：翻译 `en_us.json` 补全 `zh_cn.json`，保留用户已有条目不覆盖

### 4. UI（致敬 PCL2）
- 无边框圆角窗口（1px 描边 + 主题色柔和投影），支持拖拽标题栏移动、双击最大化、四边/四角缩放
- 46px 主题色渐变标题栏：白色 Logo / 名称 / 版本 + 引擎状态胶囊 + 自绘窗口按钮（最小化 / 最大化 / 还原 / 关闭，关闭悬停变红）
- 左侧 186px 白色导航栏：图标 + 文字，选中态浅主题色底 + 主色文字 + 左侧色条，底部版本信息
- 内容区：亮主色 → 主色 → 深主色的对角渐变 + 左上柔光 + 装饰圆点（可关闭），卡片浮于其上
- 卡片：白色 82% + 圆角 6px + 自绘柔和投影（不用 QGraphicsEffect，避免与透明度动画冲突）
- 组件全部自绘：导航项、入口行、分段标签（滑块动画）、状态胶囊（呼吸点）、Toast（滑入淡出）、
  平滑进度条、主题色色块、窗口按钮；输入框 / 表格 / 滚动条用 QSS 统一主题
- 动效（PCL2 动效语言）：
  - 切页：旧页快照快速淡出 → 新页侧向滑入 + 淡入（两段错开，无重影）
  - 首次进入：卡片逐张错落淡入，启动时窗口 0.965→1 回弹
  - 交互：按钮按下轻微缩放、入口行悬停高亮 + 箭头右移、导航悬停渐显、进度条缓动、Toast 滑入
- 图标：Segoe MDL2 Assets 渲染为 3x Pixmap（任意 DPI 清晰）；QSS 所需小图标由 `icons.py` 生成 PNG

#### 设置页（5 个分区）
- **推理引擎**：运行状态 / 预计显存、一键性能预设（省内存·均衡·高吞吐）、
  GPU 层数、并行槽位、上下文、KV 精度、端口、内存页回收、模型信息与打开模型目录
- **翻译**：每批条目数、每批字符预算、本地并发线程、采样温度（0~1 滑条）、
  语言文件格式、强制重翻、就地替换、启用术语表、完成后自动打开输出目录
- **个性化**：主题色（5 套 + 自定义）、背景模式/图片/暗化/装饰圆点、
  页面与卡片动画、记住窗口大小与位置、窗口圆角
- **输出**：输出目录选择/打开、当前产物数量
- **数据**：缓存条目/占用统计、**清理缓存**（二次确认）、打开数据目录；
  术语表词条统计与跳转；打开程序目录 / 配置文件
- 危险操作使用自绘 `ConfirmDialog`（无边框卡片 + 取消/红色确认），不弹原生消息框

### 5. 工程与性能（全量代码审查后）
- **修复**：整合包 overrides 在 ZIP 关闭后才提取（CF / Modrinth 包此前必定识别失败）；
  带前后空格的语言条目查不到译文（按 strip 兜底）；`QPen(颜色字符串, 宽度)` 非法重载；
  文件对话框事件被窗口缩放过滤器误接管；配置写入非原子（改为 tmp + replace）
- **性能**：任务表增量刷新（300 行 4.8 → 3.7 ms/次）；背景图缩放结果缓存
  （拖动窗口不再逐帧缩放壁纸）；MDL2 图标 pixmap 缓存；overrides 流式拷贝；
  术语批量导入只落盘一次；`glyph_pixmap`/`_recent` 等重复重建消除
- **清理**：删除未使用的函数 / 类 / 导入（`write_merged_resourcepack`、`find_shader_langs`、
  `split_escape_newlines`、`GhostButton`、`elide`、`current_name` 等），
  去掉重复的 ZIP 写入分支与无用变量
- 自绘 `paintEvent` 统一加 `guard_paint` 兜底：绘制异常只打印一次且保证 `QPainter` 及时结束

## 实施步骤

1. 环境准备：`pip install PySide6 requests`；下载 llama.cpp CUDA 预编译包放入 runtime/
2. core 层（engine → translator → cache/glossary → parsers），每步用命令行脚本自测
3. UI 骨架：theme + main_window + 四个页面静态布局
4. 接线：页面 ↔ QThread 后台任务、进度信号、产物输出
5. 端到端验证：真实模组 jar + 光影 zip 走完整流程，产物结构人工检查
6. （可选后续）PyInstaller 打包单目录发行

## 风险与对策

- hunyuan-dense 需较新 llama.cpp → 取最新官方 release；CUDA 不兼容时回退 Vulkan/CPU 版
- 模型对 MC 专名不稳 → 术语表强制替换 + 缓存人工修订
- 批量翻译漏行/错位 → 编号解析校验 + 逐条回退

## 打包与分发

- 两种产物，同一套源码：
  - `dist/MCTL-1.0.0-portable.zip`（推荐）：解压即用，双击 `MCTL.exe`，
    删目录即卸载，无需管理员权限；ZIP 2.53 GB / 解压 2.88 GB
  - `dist/MCTL-Setup-1.0.0.exe`：单文件安装器（.NET 自编译），
    建快捷方式与卸载项，装到 `%LOCALAPPDATA%\Programs\MCTL`
- 两者都内置 CPython 3.12 + PySide6 + 混元模型 + llama.cpp，用户无需装 Python
- 启动流程：先显示 MCTL 启动画面（Logo + 进度 + 引擎状态），
  引擎就绪（或最多 3 秒）后淡出进入主界面；启动画面在 `app/ui/splash.py`
- 构建：`python build/pack_portable.py` / `python build/pack.py`（详见 `build/BUILD.md`）
- 体积构成：模型 1.82 GB + 推理引擎 0.81 GB + Python/PySide6 0.38 GB
