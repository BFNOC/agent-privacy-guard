# Claude Text Guard

本页示例适用于独立安装、仅用 Python 的规则插件。放在完整项目的 `plugins/claude-code` 目录内时，插件使用同一套本机 Magpie 和中文规则，依赖 Docker，预览结果和命中范围有差异。引擎失败会停止处理。详见[完整项目](../../docs/privacy.zh-CN.md#中文保护范围)和[原生模式](../../docs/clients.zh-CN.md#claude-code-原生界面)。

这是一个可单独加载的本地试用版，适合 Linux、Python 3.10 或更新版本和支持插件的 Claude Code。只用 Python 标准库。插件不改全局设置，不接管登录，也不自行访问网络。进入 chat 或启动 Claude Code 后，Claude Code 仍按已有设置正常请求模型。需要有效的账号访问权限。

## 离线预览

在本目录执行以下命令。示例只使用虚构资料。

    printf '%s\n' '把星灯市晨风小学的课表发给李老师，邮箱 demo@example.test。' | ./guard.py preview

没有个人词表时，预期显示「把【学校1】的课表发给【称呼1】，邮箱 【邮箱1】。」预览自己的文本时，直接运行下方命令，粘贴文本，回车后按 Ctrl+D。这样原文不进入 shell 命令历史。终端仍会显示输入与预览，注意终端录屏、滚屏记录和剪贴板。

    ./guard.py preview

## 填写个人词表

校名、姓名、地名和地址需要结合上下文理解。内置规则只能覆盖一部分写法。建议把完整校名、曾用名、简称、校区、所在地区和需要保护的人名分别写入本机词表。在本目录运行以下命令创建一份私有副本。已有文件不会被覆盖。

    mkdir -p -m 700 ~/.config/claude-text-guard
    test -e ~/.config/claude-text-guard/words.txt || install -m 600 words.example.txt ~/.config/claude-text-guard/words.txt

编辑 `~/.config/claude-text-guard/words.txt`，用 UTF-8 保存。每行一个字面词，较长的词优先，匹配时忽略大小写。空行和去除首尾空白后以 `#` 开头的行会被跳过。词表以明文存放，请放在同步盘、镜像和 Git 仓库之外。

- 未创建词表时，插件仅使用内置规则。文件存在时，独立插件要求去重后有 **1–4096 个词条**。空文件、只有注释或超过上限都会使检查失败。修改后重启 `chat`。
- 与[完整过滤器](../../docs/privacy.zh-CN.md#私有词表)共用时，请使用不超过 256 KiB 的普通文件，避免符号链接。完整过滤器按有效行计数，重复行也占用名额。

## 凭据检测

内置规则会遮盖部分私钥、带标签的密码、Bearer 令牌、GitHub 令牌等，也能识别以下五类格式。规则只检查文本形状，不会联网验证。虚构值也可能被替换。

| 类型 | 部分可识别前缀 |
|---|---|
| AWS 访问密钥 ID | `AKIA`、`ASIA`、`ABIA`、`ACCA` |
| GitLab 个人访问令牌 | `glpat-` |
| Slack 令牌 | `xoxa-`、`xoxb-`、`xoxp-`、`xoxr-`、`xoxs-` |
| Stripe 正式环境密钥 | `sk_live_`、`rk_live_` |
| SendGrid API 密钥 | `SG.` |

前缀相同也可能因长度、字符或分隔符不同而漏检。不要用真实凭据测试，也不要将凭据存入词表。这五类规则改编自 claude-code-redact，详见[第三方声明](../../THIRD_PARTY_NOTICES)。

## 两种用法

### 让对话先经过本机替换

    ./guard.py chat

终端每输入一行发送一轮，空行会跳过，输入 `/exit` 退出。每次启动创建独立会话，后续轮次用相同会话 ID 恢复。管道输入会将多行作为一次提问发送。程序借助 Claude Code 的 `-p` 模式工作，工具权限、交互体验会与全屏界面有差别。原文只交给本地过滤程序，传给 Claude Code 的是处理后的文本。已识别内容同值复用编号，编号映射只留在当前进程内存里。回复保留占位符，写入文件前要核对变更。

### 保留 Claude Code 原生界面

在工作项目目录执行以下命令，路径按实际安装位置调整。

    claude --plugin-dir "/path/to/agent-privacy-guard/plugins/claude-code"

仅这次启动加载插件，退出后直接运行 `claude` 即可恢复原来的启动方式。`UserPromptSubmit` 对命中规则的提示执行拦截，需修改后重发。该钩子无法原地改写提示。原生模式下，原文在拦截前已进入 Claude Code，可能留在本机历史或被同一事件的其他钩子看到。若有 Claude-Mem 等插件，优先使用 `chat` 预处理输入。请勿把 `--bare` 或禁用钩子的配置视为受保护的模式。

## 保护边界

- 检测部分中文学校名称、老师称呼、带标签的姓名、手机号码、身份证号样式、邮箱、常见密钥与凭据。容易漏掉缺少标签的人名、简称、地址、变形或拆分的字符串，也可能误伤普通句子。建议先离线试几段典型资料。默认不内置真实项目词表。
- 两种 Claude Code 模式都加载本插件。它尝试替换成功的 Read 文本内容、Bash 标准输出及错误输出、Grep 的 content 字段。工具结果的编号在每次钩子调用时独立生成。工具已经在本机运行，可能接触原文，其他并行钩子也可能读到原始结果。不要把插件当作保护原始数据库或生产凭据的唯一措施。
- 本插件无 OCR。原生界面会阻止客户端标记为附件的直接提交，直接 Read 常见图片、PDF 或私有词表也会被拒绝，只有[带 `--images` 启动的原生模式](../claude-native/README.md#masked-images)会放行 PNG 和 JPEG，交给它打码。无法保证拦截 @文件引用、其他工具、MCP、命令生成的图片或读取同一个文件的其他途径。
- 不覆盖所有模型请求、项目指令、自动上下文、路径、历史会话、失败工具、子进程、遥测或备份。钩子超时、未加载或客户端行为变化也可能绕过过滤。Claude Code 在钩子超过 120 秒后会照常使用未过滤的内容，因此插件在 110 秒时主动结束：工具结果换成固定提示，提交则被拦截。扫描出错时处理相同。对于高敏感项目，请使用事先脱敏的工作副本。不会追溯删除已经发送过的原文。
- 这套工具处理内容隐私，不会变更地区、网络、账号或服务政策。任何脱敏方式都无法保证账号不受限制。

## 核验

在插件目录执行单元测试，覆盖五类凭据样例、空词表、长词优先、提交拦截，以及 Read、Bash、Grep 返回值处理。

    python3 -IB tests/test_guard.py

以下集成测试只使用虚构数据，在断网 Docker 容器内挂载插件和 Claude Code 可执行文件，使用容器内的回环模拟接口。需预先缓存 `python:3.11-slim` 镜像并安装 Linux 独立版 `claude`。不要挂载真实的个人主目录、凭据或项目。在插件目录运行。

    ./tests/check-offline.sh

在本机 Claude Code 2.1.354 通过了原生提交拦截、自动替换、Read、Bash 和多轮会话模拟测试。结果仅覆盖这些测试路径。`/clear`、旧会话复查和显示还原由[完整原生模式的独立测试](../../docs/development.zh-CN.md#claude-code-测试)覆盖。

[Claude Code 钩子规范](https://code.claude.com/docs/en/hooks) 和 [Magpie 官方本地脱敏说明](https://usemagpie.ai/docs/zh/masking) 介绍了两者的实现区别及限制。
