# 安全策略

## 报告问题

如果你发现安全问题（例如翻译管线被恶意 mod 语言文件触发崩溃、路径穿越、任意文件写入），
请不要直接开公开 issue，改为通过以下方式私下联系：

- 邮箱：`<your-email@example.com>`（开源时替换成你的邮箱）
- 或在 GitHub 上使用 **Security → Report a vulnerability**（私密安全公告）

我会在 7 天内确认并给出处理计划。

## 范围

- `app/` 下的所有代码
- `build/` 下的打包/安装器脚本（`installer.cs` 会读写文件系统，属于重点）

## 不在范围

- llama.cpp / PySide6 / 模型本身的漏洞（请上报给上游）
- 未签名导致的 SmartScreen 提示（不是安全漏洞，见 README 的说明）

## 发布签名

正式发布使用 SignPath Foundation 的免费开源签名，
构建产物与源码的对应关系见 CI（`.github/workflows/build.yml`）。
