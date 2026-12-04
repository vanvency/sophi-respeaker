# ASR 评测文件规范

`test-data/asr-manifest.jsonl` 是本机整体评测的样本清单。每行是一个 UTF-8 JSON 对象，路径相对于清单所在目录。用稳定且唯一的 `id` 标识样本，用 `group` 标识统计分组。同一目录内，音频 `<name>.wav` 或 `<name>.mp3` 配一份 `<name>.gt.json`。

```json
{"id":"fleurs-zh/example","group":"fleurs-zh","audio":"public-asr-zh/fleurs-cmn_hans_cn-test/example.wav","reference":"public-asr-zh/fleurs-cmn_hans_cn-test/example.gt.json","input":"clips"}
```

`*.gt.json` 统一使用 `annotation`、`source` 和 `segments`。每段包含从该文件开头计算的 `start`、`end`（秒）和用于计分的 `text`，按开始时间升序。可额外标注 `speaker`、音频哈希、原始数据路径和采集会话。公开语料的官方标注用 `published`。修订过的机器转写用 `automatic_edited`，来源或校对状态不明的本地稿用 `local_unverified`。

```json
{
  "annotation": "published",
  "source": "语料名称、版本、测试分区和许可",
  "segments": [{"start": 0.0, "end": 2.4, "text": "今天开会。"}]
}
```

| `input` | 转写方式 | 本机分组 |
| --- | --- | --- |
| `clips` | 按标注区间送入 ASR。区间相互独立且最长 25 秒。 | `fleurs-zh`、`playback-zh-digital` |
| `mix` | 把整段音频混为单声道，长录音按音频停顿切分。会议语音按标注开始时间拼接参考，抢话可能因为输出顺序不同而增加编辑数。 | `aishell4-mix`、`podcast-en` |
| `respeaker` | 对已对齐的 8 路、48 kHz、S32_LE WAV 运行生产环境的 VAD、分段、空间增强和复核。 | `playback-zh-respeaker` |

## 验证和运行

在项目根目录执行。实际网络转写使用该 shell 的 ASR 配置，服务通过 systemd 的环境文件提供配置时，可以用 `systemd-run` 继承。命令只读取评测音频。

```sh
py="$HOME/.local/share/sophi-respeaker/venv/bin/python"
"$py" benchmark_asr.py test-data/asr-manifest.jsonl --validate-only

mkdir -p recordings/asr-benchmarks
systemd-run --user --wait --pipe --collect \
  --property="WorkingDirectory=$PWD" \
  --property="EnvironmentFile=$HOME/.config/sophi-respeaker/providers.env" \
  "$py" benchmark_asr.py test-data/asr-manifest.jsonl \
  --output recordings/asr-benchmarks/result.json
```

字符准确率是 `1 − 总编辑数 / 总参考字符数`。统一转为简体并做 Unicode NFKC 和大小写归一，过滤标点、空格及其他非字母数字字符。音源直送与同源六麦录音在全量总表中各计一次，比较模型或现场条件时查看对应分组。逐例查看参考来源，自动参考可能把同一模型的错误计为正确。报告保存在 `recordings/`，含参考和实际转写文字。

音频、标注和清单保留在本机 `test-data/`。模型和工具放在 `~/.local/share/sophi-respeaker/algorithm-lab-assets/`。实验报告和历次回录留存在 `recordings/`。
