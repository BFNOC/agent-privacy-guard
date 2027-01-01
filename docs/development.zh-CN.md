# 开发与测试

[首页](../README.zh-CN.md) · [English](development.md)

从仓库根目录运行以下命令。先按[本地试用](../README.zh-CN.md#本地试用)构建镜像，测试还需要 Pillow。

## 回归测试

```sh
python3 -I test/test_sync.py
python3 -I test/check.py
python3 -I test/service.py
python3 -I test/agents.py
python3 -I test/tasks.py
python3 -IB test/ssh_tasks.py
python3 -I test/parity.py
python3 -I test/deploy.py
python3 -I plugins/claude-code/tests/test_guard.py
node test/native.mjs
```

可选复验使用 `node test/inputs.mjs`（Node 24）和 `python3 -IB test/regions.py`（Noto Sans CJK SC 与 Pillow）。在独立目录中执行 `test/parity.py` 会按需启动空闲自动退出的服务。

### Claude Code 测试

`node test/native.mjs` 测试事件处理。离线集成测试需安装独立版 Linux Claude Code 并预先缓存 `python:3.11-slim` 镜像，再执行 `./test/claude-native`。测试在断网容器中使用虚构数据和回环服务，检查多轮显示、记录钩子、`/clear`、恢复会话、文件提及、命令参数、词表失效、Write 写入保护、Read、Bash、Grep 回传和 `run_task`。另有三个容器并行检查贴图、Read、MCP 截图和子任务图片、由 Claude 启动的其他客户端，以及打码途中按 Esc。SSH 代理流程由 `python3 -IB test/ssh_tasks.py` 用模拟客户端单独测试。实际登录和第三方记忆插件需另行核验。

可选回环测试 `./test/claude-check` 和 `plugins/claude-code/tests/check-offline.sh` 也需要独立版 Linux Claude Code 和本机已缓存的 `python:3.11-slim` 镜像。

此前用断网回环模拟服务测试了 Claude Code 2.1.354、Codex 0.180.0、Pi 1.8.0 和 OpenCode 2.6.7。agy 1.6.4 和 Grok Build 1.0.116 用虚构内容做了登录后的文字输入和回复显示测试。自动测试 `python3 -I test/agents.py` 使用真实过滤器和模拟客户端。客户端升级后建议复测。

## 同步 Magpie

[子模块](../third_party/magpie)和[文件清单](../magpie.lock.json)固定同一次上游提交。普通克隆即可构建。要浏览上游可执行 `git submodule update --init --depth 1`。构建时从 Git 对象或固定版本压缩包读取所需文件，逐一校验后，在临时目录调整 Go 内部导入路径。构建时还会在 Magpie 处理重叠命中前区分密码与通用凭据。若上游代码发生变化导致插入位置无法唯一确定，构建会停止。`internal/pii/guard/coreml_first.go` 只用于 macOS 的 CoreML，构建时换成空实现。

建议在干净的独立工作目录中更新。试升级使用单独的镜像标签。正式更新在构建和测试通过后，才暂存子模块指针和有变化的清单。若已检出子模块，请检查本地修改，再用 `git submodule update` 刷新工作树。

```sh
./magpie check
# 将 SHA 设为上游完整的 40 位提交号
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

执行 `./magpie trial`、`./magpie update` 或用 `./deploy` 安装新版本时，如果本机有 Node.js，会额外运行 `node test/native.mjs`。缺少 Node.js 时会提示跳过此项。

同步时会记录上游 `THIRD_PARTY_NOTICES` 的变化，自动测试所用代码、内嵌数据和模型版本的更新。模型仓库和文件路径不变时，会校验新版文件的大小和 SHA-256，再用候选权重跑文本脱敏和图片识别测试。模型文件结构不兼容、Magpie 主许可证与随包副本除版权年份外不一致、完整性校验或测试失败时，更新会停止。

## 已知取舍

2026-12-31 审查了 `0ae92dd` 到 `11bff7a` 之间九个未审过的提交。以下问题核实后没有修改。

- **失败时放行的结果类型**：经典插件不扫描 Grep 文件名列表和非文本 Read，检查成功或失败时都一样。原生模式另有 Mod 检查。
- **私有配置整体校验**：任一客户端的设置写错，全部客户端都停止启动，避免错误设置被忽略后放行原文。
- **凭据归类**：`DB_PASSWORD_PROD` 这类带后缀的字段归为通用凭据，随 `api_key` 开关处理。没有字段名的密码由模型判断，可能仍被遮盖。
- **同起点的重叠命中**：没有找到会多放行内容的真实输入，不加处理。
- **截图**：全角数字密码和不足六位的学号只在自定义组合下可能漏遮。用 `--images auto` 时，漏遮的内容会直接发出。
- **上游同步**：按 Go 标准格式读取 import，新增内嵌文件或改动模型标签时由编译和样例测试发现。Magpie 主许可证只允许版权年份不同。
- **模型缓存**：试升级不覆盖正在使用的权重。源码目录在模型升级后每次构建会重新下载。
- **发布核对**：先写清单再核对摘要。摘要不符时发布任务停止，临时目录随任务丢弃。
- **旧版服务**：旧版收到自定义脱敏范围会拒绝请求，提示较笼统。先更新两端版本。

2027-01-01 审查了图片自动打码，即 `a7e6a69` 和 `504d833`。以下问题核实后没有修改。

- **恢复旧会话**：不带 `--images` 恢复时，旧对话里的打码图会再次发送。这些图已经打过码，也发送过。改成拦截会让旧会话无法继续。
- **其他插件的 PostToolUse 钩子**：实测能拿到 Read 和 MCP 截图的原图。根治要把打码移到 `tool.run`，并按工具分别改写结果。目前只在插件说明里提醒。
- **`NOTHING MASKED` 的图**：`ask` 由用户决定，`auto` 直接发送。一律拒绝会让多数普通截图无法使用。
- **插件异常退出**：Mod 正常卸载或有远程客户端接入时，经典插件会恢复拦截读图。Mod 崩溃时没有机会通知，仍会放行。没有在真实客户端里测过卸载和远程接入。
- **提示文字命中词表**：词表含 `declined` 这类提示用词时，后续步骤会停止，需要 `/clear`。与其他固定提示相同，放行会带来漏检。图片编号会避开词表。
- **打码文件残留**：确认期间强行结束进程，打码图会留在只有本人可读的 `/tmp/apg-<uid>/masked/`。Claude Code 本来就会缓存原图，不为此增加清理任务。
- **图片旁边的编码文字**：工具同时用文字返回图片的 Base64 时，这段文字只做普通文字检查，与以前相同。
- **输入框**：补发前后继续打字、或提示接近 64 KiB 时，可能需要重新整理或重贴。没有加锁或重试。
- **取图结果**：`view_masked_image` 的结果整条放行，内容由本插件生成。没有找到其他来源能往里面加图。

## 发布

[GitHub Actions](../.github/workflows/release.yml) 每周一新加坡时间 03:17 检查 Magpie 默认分支，需要提前同步时可手动触发。上游打标签或发布 Release 本身不会触发本项目发版。构建和虚构样例测试通过后，独立任务会重建源码和模型两份清单，分别核对摘要，再更新指针并发布带 SHA-256 的源码包。推送到 `main` 也会测试并发版，包括仅修改文档的提交。PR 只跑测试。暂停上游自动更新可停用工作流。自动测试无法排除所有上游风险。定时或手动检查上游时，若所用文件和模型版本均未变化，就会跳过发版。仅第三方声明变更也会跳过发版。

发布脚本[根据远端标签](../.github/next-version.sh)递增 `v0.2.x`。Native 插件的[版本号](../plugins/claude-native/.claude-plugin/plugin.json)单独维护。发布包生成后，工作流继续推送 GHCR 镜像。等镜像推送成功后再[升级](running.zh-CN.md)。

原创部分采用 [MIT](../LICENSE)。独立衍生自 [yetone/magpie](https://github.com/yetone/magpie) 的部分代码。上游与模型保留各自许可，分发自行构建的镜像前请核对[第三方声明](../THIRD_PARTY_NOTICES)。
