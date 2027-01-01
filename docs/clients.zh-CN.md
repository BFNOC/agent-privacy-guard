# 客户端与可选任务

[首页](../README.zh-CN.md) · [English](clients.md)

先在仓库根目录预览，再从要处理的项目目录启动客户端。跨目录运行时把 `./privacy` 换成绝对路径。客户端沿用自己的登录、权限和服务地址。

```sh
./privacy agent preview --words test/terms.txt < test/prompt.txt
./privacy agent claude --preview < test/prompt.txt
```

两条命令只在本机过滤。第一条使用样例词表，等同于 `./claude-preview test/terms.txt < test/prompt.txt`。只有通用预览接受 `--words`。第二条使用默认词表和 [Claude 专属设置](privacy.zh-CN.md#按客户端保存设置)。

## 选择客户端

| 客户端 | 默认文字模式 | `--native` 和部分工具结果 |
|---|---|---|
| `claude` | 启动前先替换。交互式文字模式保持同一个会话 | 原生界面改写普通文字提示，回复中可在本机还原词表专名。两种模式均尝试处理 Read、Bash 和 Grep 的部分结果 |
| `codex` | 在受信任项目中单次运行临时 exec | 本入口没有原生模式 |
| `pi` | 单次运行并加载临时扩展 | 扩展改写提示词及部分工具返回的文字 |
| `opencode` | 单独运行并临时加载插件，会话会在本地归档 | 插件改写提示词及部分工具返回的文字。需兼容的 2.x 客户端，且未设置 `OPENCODE_CONFIG_CONTENT` |
| `agy` | 流式 JSON 输入，提取成功的最终回复 | 本入口没有原生模式 |
| `grok` | Linux 匿名内存文件传入一条消息 | 本入口没有原生模式 |

文字模式先在本机过滤最多 64 KiB 的 UTF-8 提示，失败时停止提交。运行 `./privacy agent claude` 后每行一轮，输入 `/exit` 结束。管道输入作为一条消息。其他客户端默认接收一条消息，终端输入按 Ctrl+D 提交。请避免把私密文字写进命令行参数。

`--mask-output` 会等最终回复完整返回后再过滤，限制同为 64 KiB。它无法撤回模型请求、日志或工具操作。Pi 和 OpenCode 只复用完全相同的首条预处理输入，内容变化后会重新检查。

原生模式依赖扩展。原文可能先进入本地历史和其他插件。工具参数、附件、路径、项目文件及自动上下文可能漏过。请使用处理过的副本并[单独给图片打码](privacy.zh-CN.md#文本和图片)。只需 Python 规则时也可使用[独立 Claude 插件](../plugins/claude-code/README.md)。

## Claude Code 原生界面

运行 `./privacy agent claude --native`（Claude Code 2.1.354 起）。Agent Hub 用户可直接运行 `claudedp`。输入 `/privacy` 检查过滤状态和已放行类别。

如需在回复中看到原名，将虚构专名「青柠松塔」加入[私有词表](privacy.zh-CN.md#私有词表)，重启并确认显示 `APG ready · dictionary loaded`。未配置词表时只使用规则和模型。若缺少此命令、检查失败或预期的词表未加载，请先退出检查。

输入「我是青柠松塔」，[Claude Code Mod](https://code.claude.com/docs/en/plugins/mods/events#rewrite-or-add-to-a-prompt) 会在提交时把命中项改成类似 `我是{{TEMP_abcdefghijklmnop}}` 的文字。插件在离线扫描完成后生成随机占位符，同一会话里相同写法会复用占位符。如果模型遮盖了包含专名的整段内容，该处会保留遮盖结果。如果助手原样返回仍然有效的占位符，本机普通回复可显示原词。映射只在会话内存里，重启或恢复旧会话无法还原。工具参数、文件写入和历史消息不回填。包含链接或标记的回复可能保留占位符。

- 启动时检查 Claude Code 版本（2.1.354 起）、两个插件和本机过滤器。无词表时仅按规则和模型检测。词表在使用中失效会阻止后续普通提交，修改词表请重启。提示和模型扫描上限为 64 KiB。纯规则上下文批次上限为 512 KiB。Mod 每次过滤最长等待 120 秒（含排队），失败或超时可能阻断本轮或扣下内容。内容被扣下或提示被拒绝时，会[写明原因](../plugins/claude-native/README.md#when-content-is-withheld)。
- 只把普通专名加入词表。默认对识别出的凭据、邮箱等单向遮盖。提交事件中的附件默认会被拒绝，打过码的图也一样。启动时加 `--images`，你贴入的以及 Claude 通过 Read、MCP 截图或子任务读到的 PNG 和 JPEG，都会先在本机打码。按提示打开图片检查，选 `Send this copy` 后才发送。提示 `NOTHING MASKED` 表示没有识别到敏感文字，图片内容会原样发出。不想逐张确认可改用 `--images auto`，打码后直接发送，屏幕上只留一行结果。**自动发送时，没识别出来的人脸、二维码和小字会直接发给服务商。** Claude Code 会在本机缓存原图，插件无法阻止。详见[图片说明](../plugins/claude-native/README.md#masked-images)。部分工具返回的文字也会过滤，部分初始上下文仅用规则。`--preview` 使用外部文字模式，显示的占位符格式会不同。
- `/clear` 清空还原映射。发现其他客户端接入后，本次进程关闭显示还原。命令参数命中敏感内容时拒绝执行，避免误操作。直接编辑工具遇到未还原的标签会被拦截。Shell、外部 MCP 和自定义工具可能照常写入标签。
- 每次模型请求前，用本机规则复查 Claude Code 提供的消息视图。发现未处理的旧文字、媒体或视图无法检查时停止。不检查 Bash 命令、Edit 内容等工具参数，限制见[插件说明](../plugins/claude-native/README.md#when-content-is-withheld)。过长会话可能需要 `/clear`。它看不到最终请求的所有字段。直接加载插件并传 `--append-system-prompt` 可以把原文带进请求，项目启动器不接受此参数。不要依赖它清理历史文件、系统配置或其他插件。
- 详见[插件使用边界和回归用例](../plugins/claude-native/README.md)。

## 在本地终端授权 SSH 任务

`ssh_task` 默认关闭，与脱敏预设和 `--tasks` 相互独立。需要本地托管密码和按命令授权时，先独立核对服务器指纹，确保主机密钥已保存在 `~/.ssh/known_hosts`。从本机交互终端启动 `./privacy agent claude --native --ssh-task`，输入 `/privacy` 确认显示 `SSH ready`。无需写任务配置。用完整地址，`5.113` 这样的简写不会自动补全。**使用此工具时请在本地隐藏输入框填写密码。**

> 用 ssh_task 以 demo 登录 192.0.2.10，在 /srv/app 查看 docker compose ps 和 docker compose logs --tail 5，首次一起列出这两条命令。

Claude 可能先询问工具权限。信任当前项目时，可以只对这个项目的 `ssh_task` 选择不再询问。随后本地终端会显示目标、工作目录和命令清单。核对后输入 `60`，再在隐藏输入框填密码。这组命令可在 60 分钟内重复执行，首次只执行第一条。输入 `1` 仅允许本次执行，使用 SSH 密钥则选 `k60` 或 `k1`，直接回车拒绝。

换主机、账号、端口、目录或使用清单外的命令及参数会重新询问。拒绝新请求会保留原授权，批准后替换。撤销用 `/ssh-revoke`。如果代理正忙且未确认撤销，SSH 会暂停，请等当前命令结束后再次撤销或退出。`/clear` 清空所有任务凭据，随后可在原窗口重新授权 SSH。本地开发任务需重启。其他客户端接入或退出会关闭代理。

每条命令新建一次连接，最长运行 5 分钟。超时或断开后请先核对远端状态，避免重复部署。工作目录不限制文件访问，脚本拥有远端账号的权限。每组最多 8 条命令，每条最多 32 个可打印 ASCII 参数，加引号后总长不超过 320 字符。目录用不含空格的绝对路径。密码模式需要支持 `SSH_ASKPASS_REQUIRE` 的 OpenSSH，建议 8.4 或更新版本。暂不支持跳板机和键盘交互认证。

模型能看到目标和命令参数。被词表遮盖的地址不会自动还原，普通 Bash 也无法使用密码占位符登录。详见 [SSH 任务说明](../plugins/claude-native/README.md#ssh-tasks)和[一审取舍](../plugins/claude-native/REVIEW.zh-CN.md)。

## 在本地运行开发任务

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

**仅适用于可信的开发项目和低权限测试凭据。** 代理在主机上运行当前代码，包含 Claude 刚改过的脚本和依赖。它们能读取凭据、写文件或发网络请求。请在批准前检查改动。代理合并标准输出与错误输出，先遮盖完整凭据，再运行本地过滤。编码、拆分的值可能漏过。启动前过滤器不可用时拒绝执行。原始输出或过滤后结果超过 64 KiB 会扣下输出，命令仍可继续到正常结束或超时。授权一小时内可启动任务，`/clear`、客户端接入或退出时撤销，重新启用需重启。详见[任务配置与边界](../plugins/claude-native/README.md#local-development-tasks)。
