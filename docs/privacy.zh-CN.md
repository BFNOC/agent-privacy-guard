# 选择脱敏范围

[首页](../README.zh-CN.md) · [English](privacy.md)

默认使用 `full`。如果只需让 Agent 看到密码，保留其他类别的检测，可以先在本机预览。

```sh
printf '%s\n' '单位：晨风小学，密码123456，姓名：林示例' | ./privacy agent preview --profile full --unmask password
```

**放行的内容可能以明文进入模型请求、历史记录和工具参数。** 下例只对 Claude 放行密码，令牌和 API Key 仍按默认规则处理。

## 按客户端保存设置

把以下内容保存到 `~/.config/agent-privacy-guard/privacy.json`，然后重新启动客户端。只在这里写设置，不要写凭据。

```json
{
  "profile": "full",
  "clients": {
    "claude": {"mask": {"password": false}}
  }
}
```

用 `./privacy agent claude --preview` 或 Agent Hub 的 `claudedp --preview` 检查 Claude 的效果。进入原生界面后输入 `/privacy`，应看到 `unmasked: password`。Codex、通用预览、独立文本和图片处理仍使用 `full`。

设置按以下顺序生效。

1. 顶层 `profile` 和 `mask` 提供默认值。
2. `clients` 下使用[客户端名](clients.zh-CN.md)，例如 `claude` 或 `codex`。只写 `mask` 会覆盖指定类别，写入 `profile` 会从该预设重新开始。
3. 命令行指定 `--profile` 会跳过保存的设置。最后应用 `--mask` 和 `--unmask`，两者可以重复使用，同一类别只能选其一。

要临时恢复全部保护，运行 `./privacy agent claude --native --profile full`。收紧设置后请开新会话。恢复旧会话时，已放行过的正文会触发拦截，旧工具参数里的原文仍会发送。使用 `remote` 时请先更新两端的版本。

## 预设与类别

| 预设 | 遮盖范围 | 会放行的类别 |
|---|---|---|
| `full` 全面保护 | 地区、地址、个人信息和凭据 | 无额外放行 |
| `personal` 个人隐私 | 地区、地址和个人信息 | 密码、API Key、令牌和被识别为 `SECRET` 的通用凭据 |
| `region` 地区隐私 | 中国及其省市区县名称、地址 | 在 `personal` 的基础上也放行姓名、学校、证件、银行卡、手机、邮箱和其他个人信息 |

`text`、`image` 和 `agent` 支持下列类别。用 `--mask` 开启遮盖，`--unmask` 放行。例如 `--profile region --mask phone` 额外遮盖手机号。

| 范围 | 类别 |
|---|---|
| 地点 | `region`（中国及其省市区县，不含外国国名）、`address` |
| 个人信息 | `name`、`school`、`identity`、`bank_card`（含账号）、`phone`、`email`、`other_personal`（生日、MAC 地址和序列号） |
| 凭据 | `password`（含 PIN 码、安全码、口令、passphrase 和网址 `用户:密码@主机` 中的密码）、`api_key`（含令牌和通用凭据） |

同一设置适用于提示词、支持的工具结果和历史复查。词表和独立识别出的私钥仍受保护。同一段文字命中多个类别时，其他开启的类别仍可能遮住它。放行密码不会自动登录 SSH。写在 Git 远端网址里的令牌也按密码处理，放行后 `git remote -v` 的输出会带出明文。

## 私有词表

将专名、全称和简称逐行写入工作区外的普通文件 `~/.config/claude-text-guard/words.txt`，建议权限为 `600`。匹配忽略大小写。请勿写入凭据。独立的 `text` 和 `image` 命令可用 `-w 文件` 指定词表，用 `--no-words` 跳过默认词表。客户端文字模式和 Claude 原生模式拒绝符号链接。

词表使用 UTF-8 编码，文件最大 256 KiB，**有效行数为 1–4096**，重复行计入上限。每行一个字面词，忽略空行和去除首尾空白后以 `#` 开头的行。空文件或只有注释的文件会导致过滤失败。无需词表时可不创建该文件。独立 Python 插件[按去重后的词条计数](../plugins/claude-code/README.md#填写个人词表)。

## 中文保护范围

- 本地规则包使用 Magpie 的 `ExtraModels` 接口，命中项与上游规则及模型一起决定遮盖范围。内置中文校名、教师称呼、标注的姓名和中国地区名称。断网构建测试将相同设置下的结果与上游 `Preview` 对比，忽略占位符随机后缀。
- 公开[行政区划数据](../THIRD_PARTY_NOTICES)生成 3,545 个名称和别名，覆盖“中国”、省市常用简称和大部分区县全称。部分歧义简称依赖位置上下文。外国国名和城市不在名单中，需要时请加入私有词表。单独输入“大兴”或写“来自大兴”时按地区遮盖，“姓名：大兴”按人名遮盖。在“我在朝阳中学上学。”中只遮盖校名。
- 方言、繁体、拼音、行政变更及拆分文字可能漏检，代码字符串中的真实地名也可能被遮盖。请补充需要保护的简称和专名到个人词表。`--no-words` 仅关闭个人词表。
- 每个请求单独生成占位符。本地私有词匹配忽略大小写。Magpie 对部分测试数据有豁免，例如 `demo@example.test`。任何自动检测都有遗漏。

## 文本和图片

在仓库根目录用虚构样例测试。输出文件必须使用新路径。

```sh
./privacy text -w test/terms.txt -i test/prompt.txt
./privacy image -w test/terms.txt --require-all -i test/sample.png -o /tmp/preview.png
./privacy cover -i test/sample.png -o /tmp/layout.png
```

- `text` 接受最多 64 KiB 的 UTF-8 文本，输出到终端或用 `-o` 另存。运行 `./privacy text` 后粘贴内容，按 Ctrl+D 结束，可避免写入命令历史。终端和剪贴板仍可能保留原文。
- `image` 用 PP-OCRv6 查找文字，遮盖命中行并另存为不透明 PNG。它也检查跨框词表项。开启手机、证件或银行卡保护时，无法归类的连续六位及以上数字也可能触发遮盖。
- `cover` 始终遮盖所有识别到的文字框。输入支持 PNG 和 JPEG，最大 16 MiB、单边 4096 像素、总计 800 万像素。

图片模式下，`--require-all -w 文件` 要求每个词经归一化后至少在同一行 OCR 结果中完整出现一次，忽略英文大小写。漏掉任何一项都不生成结果。即使通过，也无法保证同一词的所有出现位置都已遮盖。

请把原件留在工作区外，只分享复核后的副本。OCR 可能漏掉小字。人脸、二维码和印章也可能保留。
