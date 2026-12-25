# Agent Privacy Guard

[English](README.md) · [下载源码](https://github.com/BFNOC/agent-privacy-guard/releases) · [第三方声明](THIRD_PARTY_NOTICES)

在本机替换敏感文字，或将截图另存为打码后的 PNG，再把检查过的副本交给 Agent。适合无桌面的 Linux 开发机。每次过滤启动一个断网容器，处理完成后退出。无需 GPU、模型 API Key、代理或长期运行的服务。

| 虚构课表 | 打码结果 |
|---|---|
| ![虚构课表](test/sample.png) | ![校名、校区、教师、电话和邮箱已遮盖](test/masked.png) |

**分享前请人工复核。** OCR 可能漏掉小字或重复出现的名称。人脸、二维码、印章等非文字内容也可能保留。把原件、敏感词表和凭据放在 Agent 工作区之外。

## 快速体验

需要 Linux x86-64、Python 3.10+、Git，以及能通过 `/var/run/docker.sock` 访问的本机 Docker Engine。首次构建联网下载固定版本的 Magpie 源码、约 67 MiB 模型相关文件、Go 构建镜像和依赖。权重不进入 Git 仓库和 Release。

```sh
git clone https://github.com/BFNOC/agent-privacy-guard.git
cd agent-privacy-guard
./magpie build
./privacy text -w test/terms.txt -i test/prompt.txt
./privacy image -w test/terms.txt --require-all -i test/sample.png -o /tmp/preview.png
```

输出文件必须是新路径。运行 `./privacy text` 后可粘贴内容，按 Ctrl+D 结束。这样可以避免将正文写进命令历史，但终端滚屏和剪贴板仍可能保留原文。

- `text` 支持 64 KiB 以内的 UTF-8 文本。结果写入标准输出或用 `-o` 另存。
- `image` 用 PP-OCRv6 定位文字，遮盖敏感行，重新编码不透明 PNG。`cover` 遮盖所有识别到的文字框。图片仅支持 PNG 和 JPEG，最大 16 MiB、单边 4096 像素、总计 800 万像素。容器上限为 2 个 CPU 和 1536 MiB 内存。
- 默认读取本机 `~/.config/claude-text-guard/words.txt`。每行一个字面词，忽略空行和以 `#` 开头的注释。可用 `-w` 指定词表或 `--no-words` 忽略词表。建议同时写入全称和简称，测试中只用模型会漏掉完整校名。
- 图片模式下，`--require-all -w 文件` 要求每个词经归一化后在 OCR 结果中至少出现一次。漏掉任何一项都不生成结果。即使通过，也无法保证同一词的所有出现位置都已遮盖。

## 直接使用预构建镜像

每次发版都生成不含模型权重的 Linux amd64 镜像。请在对应版本的源码目录中操作。命令会检查镜像上的清单摘要，下载并校验 6 个模型相关文件，随后按本机镜像 ID 启用。

```sh
image=ghcr.io/bfnoc/agent-privacy-guard:latest
docker pull "$image"
./magpie use-image "$image"
./privacy text -w test/terms.txt -i test/prompt.txt
```

若 GitHub Packages 要求登录，可从[最新发布页](https://github.com/BFNOC/agent-privacy-guard/releases/latest)下载镜像归档和校验值。核对 SHA-256 后将 `VERSION` 设为含 `v` 的发布标签，再执行以下命令。

```sh
docker load -i agent-privacy-guard-linux-amd64.tar.gz
./magpie use-image "ghcr.io/bfnoc/agent-privacy-guard:$VERSION"
```

启动器仅将 6 个模型相关文件只读挂载到容器。使用预构建镜像时请保留 `.cache/models`。执行 `./magpie build` 可切回本地构建的完整镜像。仅构建无权重镜像可用 `./magpie runtime`。

## 客户端

任何 Agent 都可使用检查过的副本。[Claude Code 文本插件](plugins/claude-code/README.md)可单独加载，按本地规则拦截提示词，处理部分工具输出。插件不会自动给附件做 OCR。

```sh
./claude-preview test/terms.txt < test/prompt.txt
```

此命令只做两次本地过滤。插件的 `guard.py chat` 会启动 Claude Code，并可能向已配置的服务发送处理后的文字。插件无法覆盖所有上下文、历史、工具、插件或网络路径。

## 同步 Magpie

[子模块](third_party/magpie)和[文件清单](magpie.lock.json)固定同一次上游提交。普通克隆即可构建。要浏览上游可执行 `git submodule update --init --depth 1`。构建时从 Git 对象或固定版本压缩包读取所需文件，逐一校验后，在临时目录调整 Go 内部导入路径。

```sh
./magpie check
# 检查差异后，设置 SHA 为上游完整的 40 位提交号
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

试升级使用单独的镜像标签。正式更新在测试通过后暂存子模块指针和清单。若已检出子模块，请检查本地修改，再用 `git submodule update` 刷新工作树。许可、内嵌数据或模型版本变化时停止，需手动核对。

## 发版与部署

[GitHub Actions](.github/workflows/release.yml) 每天新加坡时间 03:17 检查 Magpie 默认分支。上游打标签或发布 Release 本身不会触发本项目发版。所用代码发生变化时，先构建、跑虚构样例，再由独立任务复算清单摘要，更新指针并发布带 SHA-256 的源码包。推送到 main 也会测试并发版，PR 只跑测试。暂停上游自动更新可停用工作流。自动测试无法排除所有上游风险。

可选部署需要 Bash、curl、flock、Git、本机 Docker、Python 及 Pillow。定时部署还需 systemd 用户服务。新版本先构建和测试，通过后再切换目录链接。

```sh
./deploy update     # 单次安装最新发布版
./deploy enable     # 安装，并启用每日更新
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # 停止自动更新
./deploy rollback   # 切回上一次成功安装的版本
```

用户服务运行时按本机时间 05:17 检查，随机延迟不超过 15 分钟。保留旧镜像才能回滚。启用定时更新即信任后续发布的代码在当前用户的 Docker 权限下运行。默认不修改任何客户端的登录信息或全局设置。

原创部分采用 [MIT](LICENSE)。独立衍生自 [yetone/magpie](https://github.com/yetone/magpie) 的部分代码。上游与模型保留各自许可，分发自行构建的镜像前请核对[第三方声明](THIRD_PARTY_NOTICES)。
