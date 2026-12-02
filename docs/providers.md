# ASR 与 LLM 配置

服务在启动时读取环境变量。pi-179 的服务通过 systemd 用户单元加载 `~/.config/sophi-respeaker/providers.env`。文件权限应为 `600`，格式为每行一个 `KEY=value`。

| 变量 | 用途 | 默认值 |
| --- | --- | --- |
| `ASR_URL` | ASR 的完整转写接口地址，包含 `/audio/transcriptions` | 现有内网 ASR 地址 |
| `ASR_MODEL` | ASR 模型名 | `atom` |
| `ASR_API_KEY` | ASR Bearer 密钥 | 空 |
| `LLM_BASE_URL` | LLM API 基础地址，通常以 `/v1` 结尾 | 空 |
| `LLM_MODEL` | LLM 模型名 | 空 |
| `LLM_API_KEY` | LLM Bearer 密钥 | 空 |
| `LLM_TIMEOUT_SECONDS` | LLM 请求超时秒数 | `60` |

首次接入 systemd 时，用 `systemctl --user edit sophi-respeaker` 添加以下覆盖配置。

```ini
[Service]
EnvironmentFile=%h/.config/sophi-respeaker/providers.env
```

修改配置后运行 `systemctl --user restart sophi-respeaker`。测试或手动启动时，也可以直接通过进程环境传入这些变量。

在录音台点击「生成总结」后，后端把页面当前保留的已复核文本发往配置的 `/chat/completions`。开始新录音时清空上一场的页面转写和总结。停止后，仍可继续接收同一场尚在复核的尾段；上一场迟到的复核结果不会进入新一场。手动总结最多使用这一场最新的 100 条转写。超过 24,000 个字符时，总结使用最新的 24,000 个字符。生成结果在当前页面显示。

自动总结默认开启。录音期间，设备每隔 30 秒检查最近 60 秒结束、且已复核的片段。窗口为空或与上次成功总结的内容相同时跳过请求。可在录音台右侧修改间隔和窗口（5 至 3600 秒），也可以关闭自动总结。设置全设备共享并保存在 `~/.config/sophi-respeaker/summary.json`，可用 `SUMMARY_SETTINGS_FILE` 指定其他路径。

## 会议录音转写音频

`ASR_AUDIO_PROFILE=enhanced` 使用第 3–8 路六麦混音，并对人声做频带过滤、轻量降噪和音量调整。没有显式指定通道时默认启用增强。若已有 `ASR_MIC_CHANNEL` 设置，保持单麦模式，除非显式指定增强模式。用 `ASR_AUDIO_PROFILE=single` 可切换到单麦原音；`ASR_MIC_CHANNEL` 默认取第 5 路，可选第 3–8 路。临时字幕和复核共用这套转换，输出为 16 kHz、16 位单声道。原始滚动 WAV 仍保存 ALSA 返回的全部 8 路数据。上传调用已有的 ASR 接口，由独立线程执行，另一个线程接收并发布结果。当前接口在同一个 HTTP 请求里接收音频并执行云端转写。失败片段记录在日志中，原始录音按已有滚动存档规则保留。

pi-179 实测使用 `plughw:CARD=seeed8micpio,DEV=0`。应用请求 48 kHz / S32_LE / 8 路，检查时 PIO ALSA 硬件参数为 16 kHz / S32_LE / 8 路，插件负责采样率转换。抽样录音的低 8 位均为零，不能据此推断 ADC 的有效信噪位数。第 3–8 路有活动麦克风信号，第 1–2 路近静态。物理编号与 PCB 上的方位仍需逐麦克风实测。

采集诊断报告每路 RMS、峰值和录音会话内累计到达 PCM 满刻度的样本数。ALSA 溢出发生在整个交织流，所有通道共同受影响。掉帧诊断以 ALSA 报告的溢出次数和最短持续时间为依据。普通 PCM 字节流没有序号，无法从这些指标得到精确丢帧数。
