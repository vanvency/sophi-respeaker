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

在录音台点击「生成总结」后，后端把页面当前保留的已复核文本发往配置的 `/chat/completions`。页面最多保留 100 条转写。超过 24,000 个字符时，总结使用最新的 24,000 个字符。生成结果在当前页面显示。

自动总结默认开启。录音期间，设备每隔 30 秒检查最近 60 秒结束、且已复核的片段。窗口为空或与上次成功总结的内容相同时跳过请求。可在录音台右侧修改间隔和窗口（5 至 3600 秒），也可以关闭自动总结。设置全设备共享并保存在 `~/.config/sophi-respeaker/summary.json`，可用 `SUMMARY_SETTINGS_FILE` 指定其他路径。
