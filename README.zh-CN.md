# Agent Privacy Guard

[English](README.md) · [下载](https://github.com/BFNOC/agent-privacy-guard/releases/latest) · [安装与升级](docs/running.zh-CN.md)

用 [Magpie](https://github.com/yetone/magpie) 在本机替换提示词中的地名、姓名和凭据，再由 Claude Code、Codex 等客户端发送。过滤器在断网容器里运行，无需网关，也不用改模型服务地址。

## 本地试用

需要 Linux x86-64、Python 3.10+、Git 和 Docker。首次构建需要联网。最后一条命令只做预览，无需安装或登录 Claude。

```sh
git clone https://github.com/BFNOC/agent-privacy-guard.git
cd agent-privacy-guard
./magpie build
printf '%s\n' '请把晨风小学的课表发给 alex@training-sample.dev' | ./privacy agent claude --preview --profile full
```

预览结果中的随机后缀每次都会变化。

```text
请把{{SCHOOL_tom4nluf}}的课表发给 {{EMAIL_jzszf66r}}
```

## 日常使用

| 任务 | 命令 |
|---|---|
| 启动 Claude Code 原生界面 | `./privacy agent claude --native`，进入后用 `/privacy` 检查状态 |
| 向 Codex 提交一条提示 | `./privacy agent codex < test/prompt.txt` |
| 只在本机处理文本 | `./privacy text -i test/prompt.txt` |
| 手动给截图打码 | `./privacy image -i test/sample.png -o review.png` |

默认的 `full` 预设会遮盖检测到的地区、个人信息和凭据。可以[按客户端调整脱敏范围](docs/privacy.zh-CN.md)，例如只对 Claude 放行密码。**放行的内容可能以明文进入模型请求、历史记录和工具参数。**

| 虚构课表 | 打码后的 PNG |
|---|---|
| ![原始课表](test/sample.png) | ![校名、校区、教师、电话和邮箱已遮盖](test/masked.png) |

**分享前请复核。** 原生模式只覆盖部分事件。贴进客户端的图片和 PDF 默认不会打码。Claude 原生模式默认拒绝所有附件，启动时加 `--images` 可[给贴图和 Claude 读到的图打码，确认后再发送](docs/clients.zh-CN.md)。其他模式可能直接发送原图，请先用上面的命令打码。发送前都要检查小字、人脸和二维码。

[六种客户端与可选任务](docs/clients.zh-CN.md) · [词表与图片处理](docs/privacy.zh-CN.md#私有词表) · [开发与测试](docs/development.zh-CN.md) · [MIT 许可](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES)
