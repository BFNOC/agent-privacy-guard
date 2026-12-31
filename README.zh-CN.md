# Agent Privacy Guard

[English](README.md) · [下载源码](https://github.com/BFNOC/agent-privacy-guard/releases) · [更新工作流](.github/workflows/release.yml) · [第三方声明](THIRD_PARTY_NOTICES)

在本机替换敏感文字，或将截图另存为打码后的 PNG，再把检查过的副本交给 Agent。适合无桌面的 Linux 开发机。默认按需启动断网容器，重复请求复用模型，空闲 15 分钟退出。也可单次运行、保持常驻或显式通过 SSH 共用一台可信服务器。无需 GPU、模型 API Key 或代理。

| 虚构课表 | 打码结果 |
|---|---|
| ![虚构课表](test/sample.png) | ![校名、校区、教师、电话和邮箱已遮盖](test/masked.png) |

**分享前请人工复核。** OCR 可能漏掉小字或重复出现的名称。人脸、二维码、印章等非文字内容也可能保留。把原件、敏感词表和凭据放在 Agent 工作区之外。

## 快速体验

需要 Linux x86-64、Python 3.10+、Git，以及能通过 `/var/run/docker.sock` 访问的本机 Docker Engine。首次构建联网下载固定版本的 Magpie 源码、约 67 MiB 模型相关文件、Go 构建镜像和依赖。也可直接解压 Release 源码包构建，无需 Git 历史。权重不进入 Git 仓库和 Release。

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

### 选择脱敏范围

默认使用 `full`，保留原有检测范围。只想让 Agent 使用密码时，启动 Claude Code 可以用 `./privacy agent claude --native --profile full --unmask password`，API Key 和令牌仍按原规则遮盖。先用虚构内容预览。

```sh
printf '%s\n' '我在深圳，密码123456，姓名：林示例' | ./privacy agent preview --profile full --unmask password
./privacy agent claude --native --profile personal
./privacy agent codex --profile region
```

| 预设 | 遮盖范围 | 会放行的类别 |
|---|---|---|
| `full` 全面保护 | 原有地区、个人信息和凭据检测 | 无额外放行 |
| `personal` 个人隐私 | 地区、地址和个人信息 | 密码、API Key、令牌和被识别为 `SECRET` 的通用凭据 |
| `region` 地区隐私 | 国家、地区、地名和地址 | 在 `personal` 的基础上也放行姓名、学校、证件、银行卡、手机、邮箱和其他个人信息 |

**放行的内容可能以明文进入模型服务、历史记录和工具参数。** 选项对提示词、受支持的工具结果和历史复查一起生效。它不会自动登录 SSH。私有词表、独立识别出的私钥等仍然生效。同一段内容命中多个类别时，仍开启的类别可能遮住它。检测器可能漏检或误判。

`text`、`image` 和 `agent` 共用设置。用 `--mask 类别` 开启、`--unmask 类别` 关闭，均可重复使用。可选类别有 `region`（含国家）、`address`、`name`、`school`、`identity`、`bank_card`（含账号）、`phone`、`email`、`other_personal`（生日、MAC 地址和序列号）、`password`、`api_key`（含令牌及其他通用凭据）。图片按整行遮盖。开启手机号、证件或银行卡保护时，无法归类的连续六位及以上数字也可能被遮盖。`cover` 始终遮盖所有识别出的文字。

要沿用原来的启动命令，可以在 `~/.config/agent-privacy-guard/privacy.json` 保存设置。下面的配置仅对 Claude 放行密码，包括通过 Agent Hub 的 `claudedp` 启动时。Codex、其他客户端、独立文本和图片处理沿用 `full`。

```json
{
  "profile": "full",
  "clients": {
    "claude": {"mask": {"password": false}}
  }
}
```

顶层的 `profile` 和 `mask` 对所有客户端生效。`clients` 下填客户端名（如 `claude`、`codex`），单独的 `mask` 继承并覆盖顶层设置，单独的 `profile` 会从该预设重新开始。用 `./privacy agent claude --preview` 或 `claudedp --preview` 检查 Claude 的设置，通用的 `./privacy agent preview` 只读取顶层。

不要在配置里写凭据。命令行显式指定 `--profile` 会替换整份文件配置，再应用命令行开关。新设置在下次启动客户端时生效。Claude 原生界面的 `/privacy` 会列出已放行类别。升级后请使用匹配的新镜像，`remote` 模式下自定义范围也要求服务端更新。

### 私有词表

`text` 和 `image` 在本地模式下默认读取 `~/.config/claude-text-guard/words.txt`。可用 `-w 文件` 指定其他词表，或用 `--no-words` 跳过。建议同时写入全称和简称，测试中只用模型会漏掉完整校名。

词表使用 UTF-8 编码，文件最大 256 KiB，**有效行数为 1–4096**，重复行计入上限。每行一个字面词，忽略空行和去除首尾空白后以 `#` 开头的行。空文件或只有注释的文件会导致过滤失败。无需词表时可不创建该文件。独立 Python 插件[按去重后的词条计数](plugins/claude-code/README.md#填写个人词表)。

### 图片检查

图片模式下，`--require-all -w 文件` 要求每个词经归一化后至少在同一行 OCR 结果中完整出现一次，忽略英文大小写。漏掉任何一项都不生成结果。即使通过，也无法保证同一词的所有出现位置都已遮盖。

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

1. 在可信 Linux 服务器上执行下方的 `./deploy update` 或 `./deploy enable`。默认按需启动，也可在服务器执行 `~/.local/share/agent-privacy-guard/current/privacy start`。
2. 客户端只需要本项目的 `privacy` 脚本、Python 3.10+ 和 OpenSSH。先独立核验并保存主机密钥，配置可免交互登录的 SSH 别名，例如 `guard-box`。各虚拟机连接同一服务器账号即可共享服务。
3. 使用表格中的 `remote` 命令。**服务器能看到原始文本或图片，以及本次选择的整个词表。** `text` 和 `image` 必须明确传入 `-w 文件` 或 `--no-words`，不会自动传输本机默认词表。`cover` 不使用词表。SSH 失败会停止处理。远端只需要现有 SSH 入口，服务管理命令在服务器执行。

## 直接使用预构建镜像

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

## 客户端

安装完整源码和过滤器后，先从项目根目录运行本地预览。下面两条命令使用同一份示例词表，无需安装客户端或登录。

```sh
./privacy agent preview --words test/terms.txt < test/prompt.txt
./claude-preview test/terms.txt < test/prompt.txt
```

在 `privacy agent` 下，只有 `preview` 子命令接受 `--words`。指定客户端名后加 `--preview` 会使用默认词表。以下其余示例会启动已安装的客户端，沿用它自己的登录、工具权限和服务地址。请在要处理的工作目录里运行，需要时把 `./privacy` 换成绝对路径。过滤器本地离线运行，客户端仍会请求其配置的服务。

```sh
./privacy agent claude --preview < test/prompt.txt
./privacy agent claude
./privacy agent claude --mask-output
./privacy agent claude --native
./privacy agent pi --native
```

优先支持 Claude Code。终端下每行一轮，`/exit` 结束。管道输入作为一条消息。把 `claude` 换成其他客户端名即可使用对应适配器。其余五端默认读入一条消息，在终端按 Ctrl+D 提交。请避免把私密文字写进命令行参数。

| 客户端 | 默认文字模式 | `--native` 和部分工具结果 |
|---|---|---|
| `claude` | 启动前先替换。交互式文字模式保持同一个会话 | 原生界面改写普通文字提示，回复中可在本机还原词表专名。两种模式均尝试处理 Read、Bash 和 Grep 的部分结果 |
| `codex` | 在受信任项目中单次运行临时 exec | 本入口没有原生模式 |
| `pi` | 单次运行并加载临时扩展 | 扩展改写提示词及部分工具返回的文字 |
| `opencode` | 单独运行并临时加载插件，会话会在本地归档 | 插件改写提示词及部分工具返回的文字。需兼容的 2.x 客户端，且未设置 `OPENCODE_CONFIG_CONTENT` |
| `agy` | 流式 JSON 输入，提取成功的最终回复 | 本入口没有原生模式 |
| `grok` | Linux 匿名内存文件传入一条消息 | 本入口没有原生模式 |

文字模式接受最多 64 KiB 的 UTF-8 提示。六个适配器将原文交给同一个本机 Magpie 引擎，使用规则、AstrLink Guard 和下述中文规则包。普通提示做一次模型推理。Pi 和 OpenCode 只复用第一条完全相同的预处理文本，改动后的内容重新检查。Claude 对可见历史及已处理的提交做规则复核。工具结果和附件另行处理。不会再用独立 Python 凭据表达式改写普通源码。请勿在词表中保存凭据。如果需要让密码留在本机，请使用下文的可选 SSH 任务，并在本机输入密码。

### 中文保护范围

- 本地规则包使用 Magpie 的 `ExtraModels` 接口，命中项与上游规则及模型一起决定遮盖范围。内置中文校名、教师称呼、标注的姓名和中国地区名称。断网构建测试将相同设置下的结果与上游 `Preview` 对比，忽略占位符随机后缀。这个配置增加了中文保护，未运行 Magpie 网关。
- 公开[行政区划数据](THIRD_PARTY_NOTICES)生成 3,545 个名称和别名，覆盖“中国”、省市常用简称和大部分区县全称。例如“广东”“深圳”“朝阳区”会遮盖，“朝阳升起”和“世界和平”保留。部分歧义简称依赖位置上下文。单独输入“大兴”或写“来自大兴”时按地区遮盖，“姓名：大兴”按人名遮盖。在“我在朝阳中学上学。”中只遮盖校名。
- 方言、繁体、拼音、行政变更及拆分文字可能漏检，代码字符串中的真实地名也可能被遮盖。请补充需要保护的简称和专名到个人词表。`--no-words` 仅关闭个人词表。
- `image` 保留图片专用标签、地区和跨识别框词表检查，命中时遮整行。六个快捷入口没有统一的自动图片上传拦截。先用 `image` 或 `cover` 另存和复核。
- 每个请求单独生成占位符。本地私有词匹配忽略大小写。Magpie 对部分测试数据有豁免，例如 `demo@example.test`。任何自动检测都有遗漏。

[私有词表](#私有词表)请使用普通文件。客户端文字模式和 Claude 原生模式均拒绝符号链接。文字模式过滤失败时不提交。

`--mask-output` 还会在显示前过滤最终文字回复，需等回复完整返回，同样限制 64 KiB。它无法撤回之前的模型请求、日志或工具操作。无需反代、修改服务地址或安装全局钩子。

原生模式只靠扩展处理部分事件，原文可能先进入本地历史和其他插件。扩展未加载、工具参数、附件、路径、项目文件和自动上下文都可能漏过。建议使用已脱敏的工作副本，图片另行打码并复核。[独立 Claude 插件](plugins/claude-code/README.md)也可脱离 Docker 单独使用 Python 规则。

此前用断网回环模拟服务测试了 Claude Code 2.1.354、Codex 0.180.0、Pi 1.8.0 和 OpenCode 2.6.7。agy 1.6.4 和 Grok Build 1.0.116 用虚构内容做了登录后的文字输入和回复显示测试。自动测试 `python3 -I test/agents.py` 使用真实过滤器和模拟客户端。客户端升级后建议复测。

### Claude Code 原生界面

在工作区外创建私有词表 `~/.config/claude-text-guard/words.txt`，权限建议为 `600`。每行写一个专名，如虚构的「青柠松塔」。运行 `./privacy agent claude --native`，进入原生界面后先输入 `/privacy`。确认显示 `APG ready · dictionary loaded`。如果没有此命令、显示不可用或未加载预期的词表，请先退出检查。首次使用请用虚构数据。

输入「我是青柠松塔」，[Claude Code Mod](https://code.claude.com/docs/en/plugins/mods/events#rewrite-or-add-to-a-prompt) 会在提交时把命中项改成类似 `我是{{TEMP_abcdefghijklmnop}}` 的文字。插件在离线扫描完成后生成随机占位符，同一会话里相同写法会复用占位符。如果模型遮盖了包含专名的整段内容，该处会保留遮盖结果。如果助手原样返回仍然有效的占位符，本机普通回复可显示原词。映射只在会话内存里，重启或恢复旧会话无法还原。工具参数、文件写入和历史消息不回填。包含链接或标记的回复可能保留占位符。

- 启动时检查 Claude Code 版本（2.1.354 起）、两个插件和本机过滤器。无词表时仅按规则和模型检测。词表在使用中失效会阻止后续普通提交，修改词表请重启。提示和模型扫描上限为 64 KiB。纯规则上下文批次上限为 512 KiB。Mod 每次过滤最长等待 120 秒（含排队），失败或超时可能阻断本轮或扣下内容。内容被扣下或提示被拒绝时，会[写明原因](plugins/claude-native/README.md#when-content-is-withheld)。
- 只把普通专名加入词表。默认对识别出的凭据、邮箱等单向遮盖。提交事件中的附件会被拒绝。部分工具返回的文字也会过滤，部分初始上下文仅用规则。`--preview` 使用外部文字模式，显示的占位符格式会不同。
- `/clear` 清空还原映射。发现其他客户端接入后，本次进程关闭显示还原。命令参数命中敏感内容时拒绝执行，避免误操作。直接编辑工具遇到未还原的标签会被拦截。Shell、外部 MCP 和自定义工具可能照常写入标签。
- 每次模型请求前，用本机规则复查 Claude Code 提供的消息视图。发现未处理的旧文字、媒体或视图无法检查时停止。不检查 Bash 命令、Edit 内容等工具参数，限制见[插件说明](plugins/claude-native/README.md#when-content-is-withheld)。过长会话可能需要 `/clear`。它看不到最终请求的所有字段。直接加载插件并传 `--append-system-prompt` 可以把原文带进请求，项目启动器不接受此参数。不要依赖它清理历史文件、系统配置或其他插件。
- 详见[插件使用边界和回归用例](plugins/claude-native/README.md)。

### 在本地终端授权 SSH 任务

`ssh_task` 默认关闭，与脱敏预设和 `--tasks` 相互独立。需要本地托管密码和按命令授权时，先独立核对服务器指纹，确保主机密钥已保存在 `~/.ssh/known_hosts`。从本机交互终端启动 `./privacy agent claude --native --ssh-task`，输入 `/privacy` 确认显示 `SSH ready`。无需写任务配置。用完整地址，`5.113` 这样的简写不会自动补全。**使用此工具时请在本地隐藏输入框填写密码。**

> 用 ssh_task 以 demo 登录 192.0.2.10，在 /srv/app 查看 docker compose ps 和 docker compose logs --tail 5，首次一起列出这两条命令。

Claude 可能先询问工具权限。信任当前项目时，可以只对这个项目的 `ssh_task` 选择不再询问。随后本地终端会显示目标、工作目录和命令清单。核对后输入 `60`，再在隐藏输入框填密码。这组命令可在 60 分钟内重复执行，首次只执行第一条。输入 `1` 仅允许本次执行，使用 SSH 密钥则选 `k60` 或 `k1`，直接回车拒绝。

换主机、账号、端口、目录或使用清单外的命令及参数会重新询问。拒绝新请求会保留原授权，批准后替换。撤销用 `/ssh-revoke`。如果代理正忙且未确认撤销，SSH 会暂停，请等当前命令结束后再次撤销或退出。`/clear` 清空所有任务凭据，随后可在原窗口重新授权 SSH。本地开发任务需重启。其他客户端接入或退出会关闭代理。

每条命令新建一次连接，最长运行 5 分钟。超时或断开后请先核对远端状态，避免重复部署。工作目录不限制文件访问，脚本拥有远端账号的权限。每组最多 8 条命令，每条最多 32 个可打印 ASCII 参数，加引号后总长不超过 320 字符。目录用不含空格的绝对路径。密码模式需要支持 `SSH_ASKPASS_REQUIRE` 的 OpenSSH，建议 8.4 或更新版本。暂不支持跳板机和键盘交互认证。

模型能看到目标和命令参数。被词表遮盖的地址不会自动还原，普通 Bash 也无法使用密码占位符登录。详见 [SSH 任务说明](plugins/claude-native/README.md#ssh-tasks)和[一审取舍](plugins/claude-native/REVIEW.zh-CN.md)。

### 让 Claude 跑开发环境里的测试

Claude 原生模式可选 `--tasks dev`。在工作区外创建仅自己可读写的 `~/.config/agent-privacy-guard/tasks/dev.json`（建议权限 `600`，文件本身不能是符号链接）。把 `project` 换成项目根目录下 `pwd -P` 的输出。文件只写变量名，值留在本地。

```json
{
  "project": "/home/me/projects/demo",
  "tasks": {
    "test": {"argv": ["pnpm", "test"], "secrets": ["DATABASE_URL", "API_KEY"], "timeout": 120},
    "lint": {"argv": ["pnpm", "run", "lint"]}
  }
}
```

从该项目根目录运行 `/绝对路径/agent-privacy-guard/privacy agent claude --native --tasks dev`。如果启动环境已有这两个变量，启动器会取走它们再启动 Claude。缺少的值会在本地终端隐藏输入，管道模式缺值会停止。不要把值写进提示、词表、命令参数、配置文件或 Shell 启动文件。

输入 `/privacy` 确认出现 `tasks: test, lint`，然后说「请用 run_task 跑 test，分析失败原因」。模型只选择任务名，Claude 按正常工具权限检查。代理只给 `test` 注入这两个变量，`lint` 拿不到。添加 Python、Go 等任务也使用同一格式。普通 Bash 不回填密码，提示中的 `{{PASSWORD_…}}` 仍为单向遮盖。

**仅适用于可信的开发项目和低权限测试凭据。** 代理在主机上运行当前代码，包含 Claude 刚改过的脚本和依赖。它们能读取凭据、写文件或发网络请求。请在批准前检查改动。代理合并标准输出与错误输出，先遮盖完整凭据，再运行本地过滤。编码、拆分的值可能漏过。启动前过滤器不可用时拒绝执行。原始输出或过滤后结果超过 64 KiB 会扣下输出，命令仍可继续到正常结束或超时。授权一小时内可启动任务，`/clear`、客户端接入或退出时撤销，重新启用需重启。详见[任务配置与边界](plugins/claude-native/README.md#local-development-tasks)。

### Claude Code 测试

`node test/native.mjs` 测试事件处理。离线集成测试需安装独立版 Linux Claude Code 并预先缓存 `python:3.11-slim` 镜像，再执行 `./test/claude-native`。测试在断网容器中使用虚构数据和回环服务，检查多轮显示、记录钩子、`/clear`、恢复会话、文件提及、命令参数、词表失效、Write 写入保护、Read、Bash、Grep 回传和 `run_task`。SSH 代理流程由 `python3 -IB test/ssh_tasks.py` 用模拟客户端单独测试。实际登录和第三方记忆插件需另行核验。

## 构建、测试与同步 Magpie

[子模块](third_party/magpie)和[文件清单](magpie.lock.json)固定同一次上游提交。普通克隆即可构建。要浏览上游可执行 `git submodule update --init --depth 1`。构建时从 Git 对象或固定版本压缩包读取所需文件，逐一校验后，在临时目录调整 Go 内部导入路径。

```sh
# 测试还需要为 python3 安装 Pillow。
python3 -I test/test_sync.py
python3 -I test/check.py
python3 -I test/service.py
python3 -I test/agents.py
python3 -I test/tasks.py
python3 -IB test/ssh_tasks.py
python3 -I test/parity.py
python3 -I test/deploy.py
python3 -I plugins/claude-code/tests/test_guard.py

./magpie check
# 将 SHA 设为上游完整的 40 位提交号
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

执行 `./magpie trial`、`./magpie update` 或用 `./deploy` 安装新版本时，如果本机有 Node.js，会额外运行 `node test/native.mjs`。缺少 Node.js 时会提示跳过此项。

建议在干净的独立工作目录中更新。试升级使用单独的镜像标签。正式更新在构建和测试通过后，才暂存子模块指针和有变化的清单。若已检出子模块，请检查本地修改，再用 `git submodule update` 刷新工作树。

同步时会记录上游 `THIRD_PARTY_NOTICES` 的变化，自动测试所用代码、内嵌数据和模型版本的更新。模型仓库和文件路径不变时，会校验新版文件的大小和 SHA-256，再用候选权重跑文本脱敏和图片识别测试。模型文件结构不兼容、Magpie 主许可证与随包副本不一致、完整性校验或测试失败时，更新会停止。

可选回环测试 `./test/claude-check` 和 `plugins/claude-code/tests/check-offline.sh` 也需要独立版 Linux Claude Code 和本机已缓存的 `python:3.11-slim` 镜像。

## 发版与部署

[GitHub Actions](.github/workflows/release.yml) 每天新加坡时间 03:17 检查 Magpie 默认分支。上游打标签或发布 Release 本身不会触发本项目发版。构建和虚构样例测试通过后，独立任务会重建源码和模型两份清单，分别核对摘要，再更新指针并发布带 SHA-256 的源码包。推送到 `main` 也会测试并发版，包括仅修改文档的提交。PR 只跑测试。暂停上游自动更新可停用工作流。自动测试无法排除所有上游风险。定时或手动检查上游时，若所用文件和模型版本均未变化，就会跳过发版。仅第三方声明变更也会跳过发版。

可选复验使用 `node test/inputs.mjs`（Node 24）和 `python3 -IB test/regions.py`（Noto Sans CJK SC 与 Pillow）。在独立目录中执行 `test/parity.py` 会按需启动空闲自动退出的服务。

已验证的本地构建可放在 `~/.local/share/agent-privacy-guard/releases/local-<提交号>`，在该目录执行 `./magpie build`、上述测试和 `./deploy activate-local`。激活前自动复验六个预览与原生过滤器。不兼容的发布版会保留当前安装，尚未安装时会报错。回滚使用当前目录的 `./deploy rollback`。回滚到旧版也会恢复旧版更新行为。

可选部署需要 Bash、curl、flock、Git、本机 Docker、Python 及 Pillow。定时部署还需 systemd 用户服务。新版本先构建和测试，通过后再切换目录链接。

```sh
./deploy update     # 单次安装最新发布版
./deploy enable     # 安装，并启用每日更新
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # 停止自动更新
./deploy rollback   # 切回上一次成功安装的版本
```

用户服务运行时按本机时间 05:17 检查，随机延迟不超过 15 分钟。保留旧镜像才能回滚。如果旧服务无法报告状态，切换仍可继续，但无法沿用其并发和队列设置。启用定时更新即信任后续发布的代码在当前用户的 Docker 权限下运行。默认不修改任何客户端的登录信息或全局设置。

原创部分采用 [MIT](LICENSE)。独立衍生自 [yetone/magpie](https://github.com/yetone/magpie) 的部分代码。上游与模型保留各自许可，分发自行构建的镜像前请核对[第三方声明](THIRD_PARTY_NOTICES)。
