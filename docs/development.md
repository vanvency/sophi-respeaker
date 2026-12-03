# 开发指南

## 在哪里改

| 模块 | 负责的行为 |
| --- | --- |
| [app.py](../app.py) | Flask 页面与 API、采集生命周期、队列与工作线程、ASR、重试和摘要 |
| [speech_analysis.py](../speech_analysis.py) | 六麦混音、16 kHz WebRTC VAD、安静场景增益 |
| [transcription_segments.py](../transcription_segments.py) | 20 ms 帧切段、预卷、尾部缓存、段间重叠和文本去重 |
| [direction_processing.py](../direction_processing.py) | GCC-PHAT 方位估计、角度平滑和方向稳定策略 |
| [respeaker_io.py](../respeaker_io.py) | GPIO 按键和 SPI LED 环 |
| [capture_diagnostics.py](../capture_diagnostics.py) · [recording_storage.py](../recording_storage.py) | ALSA 溢出与逐通道电平诊断、原始录音轮转 |
| [templates/index.html](../templates/index.html) · [static/console.js](../static/console.js) · [static/console.css](../static/console.css) | 浏览器录音台、转写跟随和摘要交互 |
| [algorithm_lab.py](../algorithm_lab.py) · [tests/](../tests/) | 可选算法实验、设备上可运行的单元测试 |

`docs/superpowers/` 保存早期设计与实施计划。核对当前行为时以源代码、[设备运维](operations.md)和[服务配置](providers.md)为准。

## 数据怎样走

1. 网页的 `POST /api/start` 或硬件键触发 `start_listening()`。`capture_loop()` 启动一个连续的 `arecord` 进程。原始流是 48 kHz、8 路 S32_LE，阵列处理使用第 3–8 路。原始数据另存为滚动 WAV。
2. `SpeechActivity` 为每个 20 ms 音频帧判定语音，`SpeechSegmenter` 保存语句前约 1 秒的预卷。停顿约 2.8 秒后结算，段内保留约 0.5 秒尾音。连续语音可跨约 15 秒的软切点，但最长 20 秒，强制分割后的相邻段保留 2 秒重叠。临时字幕用当前段的最新快照，遇到正式转写积压会让位。
3. `prepare_worker()` 将完整片段转换为 16 kHz / 16 位 / 单声道，`upload_worker()` 通过 ASR HTTP 接口上传。`asr_worker()` 发布结果并清理临时文件。增强模式下，长段主结果过短会触发受限的双滤波复核，详情见[服务配置](providers.md)。
4. 按 `session` 和从该会话采集起点计数的样本位置记录正式片段。只对同会话、已确认有音频重叠的连续片段做文字去重。停录会收尾并允许该会话的正式结果继续到达，开启新会话会清掉页面历史，迟到结果只计运行指标。摘要读取正式转写，自动摘要按片段音频结束时间选窗口。

方向估计与转写共用采集流，但方向信号用于显示和 LED。生产转写使用固定六麦混音，方向角不驱动波束形成。说话人分段和本地语音模型仍在实验入口。

### 状态与前端契约

| API | 调用方式与作用 |
| --- | --- |
| `GET /` | 打开录音台 |
| `GET /api/state` | 获取 `session`、`running`、`live`、`preview`、`lines`、`summary`、`events` 和采集、队列诊断 |
| `POST /api/start` · `POST /api/stop` | 开始新录音 · 正常停录并触发尾段收尾 |
| `POST /api/summary` | 通过 JSON 调用。可带 `{"session":"当前会话 ID"}`，防止浏览器在切换会话时请求旧总结 |
| `PUT /api/summary/settings` | 传 `enabled`、`interval`、`window` 三个字段，后两项为 5–3600 秒的整数 |

时间相关字段的用途不同。`lines[].time` 是发布时刻，`lines[].audio_end` 是音频结束的 Unix 秒，段的 `start_sample`、`end_sample`、`overlap_samples` 使用 48 kHz 样本单位。复盘录音时用音频时间对齐。用户界面的绝对时间按浏览器所在时区显示。`capture_diagnostics.overruns` 是 ALSA 报告的溢出次数，读不到精确丢帧数。

## 验证改动

在 Pi 的源码目录运行。单元测试用样本和 Mock 覆盖 Flask、采集和线程边界行为，能在录音服务运行时执行。包含 FFmpeg 转换的测试需要 FFmpeg。

```sh
cd /workspace/sophi-respeaker
py="$HOME/.local/share/sophi-respeaker/venv/bin/python"
"$py" -m unittest discover -q
"$py" -m unittest tests.test_speech_analysis tests.test_transcription_segments tests.test_audio_enhancement -v
"$py" algorithm_lab.py --help
git diff --check
```

- 修改采集、方向或 GPIO 时，用 5–15 秒真人测试音验证六麦输入、方向、录停按键和 LED。检查 `capture_diagnostics` 中的帧数、峰值、溢出，以及停录后的尾段。
- 修改转写时，固定同一段实录与参考稿做 A/B；记录 CER、额外请求、延迟、掉段和编造文本。分别验短普通话、普通话混英文、停顿、纯背景声和低电平片段。已有数据和实验命令见[算法对照](algorithm-lab.md)。
- 修改摘要和浏览器时，在一次测试录音里等正式转写，验证临时字幕转正、停止后尾段、手动摘要和新会话。不同浏览器打开同一设备看到的是同一次录音。
- 发布前按[设备运维](operations.md)做实机验收。Git 只纳入与修改相关的代码、文档和可公开使用的测试夹具。私有会议录音、转写和凭据在设备上按权限管理。

## 当前质量基线

以已部署提交 `aa08e23` 为这次转写复核的基线。接手时若工作区还有声学试验，用 `git diff -- app.py tests/test_audio_enhancement.py` 查看本地差异，分别记录已验证版本、实录评测和计划发布的提交。

2026-12-03 的普通话扬声器回录里，同一 ASR 对 12 段原 MP3 重跑的 CER 为 0.6%，相对已有自动参考稿。六麦实录的语音电平明显低于数字音源，低频成分占比高。长段复核在 23 个对齐片段中将 CER 从 84.1% 降到 76.3%，整轮实录回放从 92.8% 降到 90.3%。这是单一音源的回放对照，真实远场会议和多人抢话仍缺人工标注基线。继续改声学处理时，先用固定距离、播放音量和摆位录一组可重复样本，再看改动能否在另一轮和另一段语料上复现。
