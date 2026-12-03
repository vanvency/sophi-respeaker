# Sophi ReSpeaker 会议录音台

在 Raspberry Pi 5 上用 Seeed ReSpeaker 六麦阵列采集普通话会议。网页显示音量、发言方向、临时字幕和正式转写，可按需或自动生成摘要。采集、切段与音频处理在 Pi 上完成。ASR 服务接收处理后的音频，摘要服务接收已复核文本。

## 接手入口

| 需要做的事 | 从这里开始 |
| --- | --- |
| 登录设备、恢复服务、部署或回滚 | [设备运维](docs/operations.md) |
| 修改采集、转写、摘要或网页，运行测试 | [开发指南](docs/development.md) |
| 配置 ASR、LLM 或调整转写模式 | [服务配置](docs/providers.md) |
| 对比语音算法和重跑质量测试 | [算法对照](docs/algorithm-lab.md) |

现役设备是 `pi-179`，SSH 账号为 `pi`，项目目录为 `/workspace/sophi-respeaker`，录音台使用 TCP 8080。Git 远端是 `vanvency/sophi-respeaker`，部署分支为 `master`。局域网内可按以下顺序确认环境：

```sh
ssh pi@pi-179
cd /workspace/sophi-respeaker
git status --short --branch
systemctl --user status sophi-respeaker
curl -fsS -o /dev/null http://127.0.0.1:8080/
```

若 `pi-179` 在本机或 WSL 中无法解析，请用设备管理员提供的实际地址。远程看页面可以使用 `ssh -L 8080:127.0.0.1:8080 pi@pi-179`，然后打开浏览器的 `http://localhost:8080`。应用在设备的所有网络接口监听，当前页面和 API 没有应用层登录。请仅在可信网络或 SSH 隧道中访问。

交接时，请确认接手人有自己的 SSH 登录方式、Git 仓库权限，以及通过团队约定渠道获取 ASR 和摘要服务配置的权限。Git 保存源码和文档，设备上的驱动、服务配置、录音、参考稿与模型文件需要单独交接。各项路径见[设备运维](docs/operations.md)。
