# 安装、运行与升级

[首页](../README.zh-CN.md) · [English](running.md)

已经通过 Agent Hub 安装的用户请走[受管升级](#agent-hub-受管升级)。独立安装可选[本地构建](#本地构建)、[预构建镜像](#预构建镜像)或[用户级部署](#独立部署)。

## Agent Hub 受管升级

在 **Agent Hub 仓库目录**中运行以下命令。等发布工作流把镜像推送到 GHCR 后再升级。安装器会请求 sudo 认证，重启常驻服务并更新命令行和随包插件，包括 Claude Native。

```sh
bash setup.sh --upgrade-guard
systemctl is-active "agent-hub-guard-$(id -u).service"
agent-privacy-guard status
```

确认系统服务为 `active` 且过滤器报告 `"running": true`。重新启动 `claudedp`，用 `/privacy` 检查插件和放行类别。需要回退时在同一目录运行 `bash setup.sh --rollback-guard`。

**受管安装请勿运行 `./deploy` 或手动切换 `current`。** Hub 的开机服务会检查版本，单独切换命令行可能导致服务重启失败。下文的安装、启停和定时更新命令适用于独立安装。

## 本地构建

需要 Linux x86-64、Python 3.10+、Git，以及能通过 `/var/run/docker.sock` 访问的本机 Docker Engine。首次构建联网下载固定版本的 Magpie 源码、约 67 MiB 模型相关文件、Go 构建镜像和依赖。也可直接解压 Release 源码包构建，无需 Git 历史。权重不进入 Git 仓库和 Release。

在仓库根目录运行 `./magpie build`，再执行 `./privacy text -w test/terms.txt -i test/prompt.txt`。过滤期间不需要 GPU 或模型 API Key。容器上限为 2 个 CPU 和 1536 MiB 内存。

## 预构建镜像

每次发版都生成不含模型权重的 Linux amd64 镜像。请在对应版本的源码目录中操作。命令会检查协议、两份清单和本项目运行时构建输入的摘要。旧镜像缺少构建摘要时请使用匹配的源码或在本机构建。检查通过后下载并校验 6 个模型相关文件，按本机镜像 ID 启用。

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

启动器将 6 个模型相关文件只读挂载到容器。使用预构建镜像时请保留 `.cache/models`。执行 `./magpie build` 可切回本地构建的完整镜像。仅构建无权重镜像可用 `./magpie runtime`。

## 四种运行模式

模式适用于 `text`、`image` 和 `cover`。以下例子只用虚构数据。

| 模式 | 示例 | 适用场景 |
|---|---|---|
| `auto` 默认 | `./privacy text -i test/prompt.txt -w test/terms.txt` | 间歇使用。首次请求启动服务，空闲 15 分钟后释放容器，下次自动唤醒。 |
| `once` | `./privacy text --mode once -i test/prompt.txt -w test/terms.txt` | 单次隔离。独立容器用完退出，不影响共享服务。 |
| `resident` | `./privacy text --mode resident -i test/prompt.txt -w test/terms.txt` | 高频使用。保持服务运行，直到手动停止、容器退出或重启主机。 |
| `remote` | `./privacy text --mode remote --ssh guard-box -i test/prompt.txt -w test/terms.txt` | 多台开发机通过 SSH 共用一个可信主机上的服务。 |

同一用户、安装目录和镜像共用一个本地服务。文本和 OCR 模型分别在首次使用时加载。`start` 或 `--mode resident` 会把现有自动服务转为常驻。后续 `auto` 沿用常驻设置。要恢复空闲退出，先 `stop`，再发普通请求。查询状态不会唤醒服务或推迟退出。`stop` 停止接单，已开始的工作可以继续收尾。若容器名仍被占用，请在完成后重试。

```sh
./privacy start
./privacy status
./privacy stop
./privacy text --idle-timeout 5m --text-workers 2 --image-workers 1 --max-queue 64 -w test/terms.txt -i test/prompt.txt
```

并发和超时参数在启动时生效。默认同时处理 2 个文本和 1 个图片请求，另有 64 个共享排队名额。队满或排队超过 120 秒时请求失败，不返回原文。图片耗时较长，增加并发可能触及内存上限。手动重建或更换镜像前请先停止服务。使用 `deploy` 切换版本时会停止旧服务，并在兼容版本间保留常驻设置。

共享容器通过用户私有 Unix 套接字通信，不开放 TCP 端口。词表随请求传入，文本占位符只在同一请求内复用。过滤器不写请求日志，进程内存无法保证立即清零。敏感任务可选 `once`。请只在可信主机和账号下运行。

### 多台虚拟机共用一台服务器

1. 在可信 Linux 服务器上执行[独立部署](#独立部署)中的 `./deploy update` 或 `./deploy enable`。默认按需启动，也可在服务器执行 `~/.local/share/agent-privacy-guard/current/privacy start`。
2. 客户端只需要本项目的 `privacy` 脚本、Python 3.10+ 和 OpenSSH。先独立核验并保存主机密钥，配置可免交互登录的 SSH 别名，例如 `guard-box`。各虚拟机连接同一服务器账号即可共享服务。
3. 使用表格中的 `remote` 命令。**服务器能看到原始文本或图片，以及本次选择的整个词表。** `text` 和 `image` 必须明确传入 `-w 文件` 或 `--no-words`，不会自动传输本机默认词表。`cover` 不使用词表。SSH 失败会停止处理。远端只需要现有 SSH 入口，服务管理命令在服务器执行。

## 独立部署

可选部署需要 Bash、curl、flock、Git、本机 Docker、Python 及 Pillow。定时部署还需 systemd 用户服务。新版本先构建和测试，通过后再切换目录链接。

```sh
./deploy update     # 单次安装最新发布版
./deploy enable     # 安装，并启用每日更新
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # 停止自动更新
./deploy rollback   # 切回上一次成功安装的版本
```

用户服务运行时按本机时间 05:17 检查，随机延迟不超过 15 分钟。保留旧镜像才能回滚。如果旧服务无法报告状态，切换仍可继续，但无法沿用其并发和队列设置。启用定时更新即信任后续发布的代码在当前用户的 Docker 权限下运行。默认不修改任何客户端的登录信息或全局设置。

### 本地开发版

已验证的本地构建可放在 `~/.local/share/agent-privacy-guard/releases/local-<提交号>`，在该目录执行 `./magpie build`、[回归测试](development.zh-CN.md#回归测试)和 `./deploy activate-local`。激活前自动复验六个预览与原生过滤器。不兼容的发布版会保留当前安装，尚未安装时会报错。回滚使用当前目录的 `./deploy rollback`。回滚到旧版也会恢复旧版更新行为。
