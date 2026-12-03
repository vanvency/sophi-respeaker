# ASR 与 LLM 配置

服务启动时从环境变量读取配置。pi-179 通过 systemd 用户单元加载 `~/.config/sophi-respeaker/providers.env`。每行一个 `KEY=value`，权限设为 `600`。首次创建可用以下命令，已有文件直接用编辑器修改。

```sh
mkdir -p "$HOME/.config/sophi-respeaker"
chmod 700 "$HOME/.config/sophi-respeaker"
(umask 077; set -C; : > "$HOME/.config/sophi-respeaker/providers.env")
```

把下面的示例值换成团队提供的实际配置。密钥由服务管理方发放。服务环境文件和完整运行环境含敏感信息。

```ini
ASR_URL=https://asr.example.invalid/v1/audio/transcriptions
ASR_MODEL=atom
ASR_API_KEY=
LLM_BASE_URL=https://llm.example.invalid/v1
LLM_MODEL=your-model
LLM_API_KEY=
RESPEAKER_DEVICE=plughw:CARD=seeed8micpio,DEV=0
```

| 变量 | 用途 | 代码默认值 |
| --- | --- | --- |
| `ASR_URL` | 接收 multipart 的转写完整地址，需支持 `file`、`model` 和 JSON `text` 响应 | 内网 ASR 地址，移机时显式设置 |
| `ASR_MODEL` · `ASR_API_KEY` | ASR 模型名 · 可选 Bearer 密钥 | `atom` · 空 |
| `LLM_BASE_URL` | 摘要 API 基础地址，通常以 `/v1` 结尾。应用拼接 `/chat/completions` | 空 |
| `LLM_MODEL` · `LLM_API_KEY` | 摘要模型名 · 可选 Bearer 密钥 | 空 · 空 |
| `LLM_TIMEOUT_SECONDS` | 单次摘要请求超时秒数 | `60` |
| `RESPEAKER_DEVICE` | ALSA 输入名。pi-179 通过环境选用 `plughw:CARD=seeed8micpio,DEV=0` | `hw:CARD=seeed8micvoicec,DEV=0` |
| `ASR_AUDIO_PROFILE` · `ASR_MIC_CHANNEL` | `enhanced` 或 `single` · 单麦模式下的一基 ALSA 通道编号 3–8 | 未设通道时 `enhanced`，已设通道时 `single` · `5` |
| `ASR_SEGMENT_MODE` · `ASR_PREVIEW` | `vad` 或固定块模式（可设 `fixed`） · `1` 启用 VAD 模式下的临时字幕，`0` 关闭 | `vad` · `1` |
| `CHUNK_SECONDS` | 原始滚动 WAV 分块长度。固定块模式也用该长度做转写 | `5` |
| `RECORDING_MAX_BYTES` | 原始 WAV 滚动保留上限，`0` 关闭滚动保存 | `2147483648` |
| `SUMMARY_SETTINGS_FILE` | 摘要开关、间隔和窗口的设备本地设置路径 | `~/.config/sophi-respeaker/summary.json` |
| `DIRECTION_OFFSET_DEGREES` | 安装角度偏移。逐座验证后再调整 | `0` |

现役服务已有 `EnvironmentFile=%h/.config/sophi-respeaker/providers.env`。在新单元中按[设备运维](operations.md)配置同一个路径。改完环境文件后先正常停录并留档，再重启应用单元。ASR 和摘要请求从 Pi 直接访问各自 HTTP 地址，排查网络时从 Pi 侧检查。`/api/state` 只适合可信网络，它包含内部地址与会话内容。

## 会议录音转写音频

`enhanced` 对第 3–8 路做六麦混音、人声频带过滤、轻量降噪和音量调整。`single` 取指定的一路，便于排查阵列混音。临时字幕和正式转写共用首轮转换，输出为 16 kHz、16 位单声道。原始 WAV 保存 ALSA 返回的 8 路。

增强模式下，VAD 正式段至少 8 秒且首轮字符明显偏少时，服务尝试两种增强电平与不同低频抑制的处理。两份结果都达到长度要求且文字相互印证时才采用第一份复核。队列有积压、复核超时或结果不一致时保留首轮。额外处理限 14 秒，事件记录在 `asr_retry`。固定块、单麦和临时字幕不走二次复核流程。

## 摘要和会话

在录音台点击「生成总结」后，后端把当前会话保留的正式转写交给 `/chat/completions`。手动总结最多使用最近 100 条正式转写，文本超过 24,000 字符时取末尾 24,000 字符。开始新录音会清空上一场的页面转写和总结。停止后，同一场尚在复核的尾段仍可完成。

自动总结默认开启，每隔 30 秒检查过去 60 秒结束且已复核的语音。窗口为空，或和上次成功总结内容一致时，跳过请求。可在录音台右侧修改或关闭自动总结，间隔和窗口支持 5–3600 秒。设置全设备共享并保存在 `SUMMARY_SETTINGS_FILE`。
