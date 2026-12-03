# 会议录音算法对照

在 `/workspace/sophi-respeaker` 的项目根目录运行 `algorithm_lab.py`。它读取样本文件，不占用麦克风，也不会更改录音台的配置。各模型按需加载，线上服务不依赖这些实验工具。

普通话样本目录为 `test-data/public-asr-zh/fleurs-cmn_hans_cn-test`。每组使用同名 WAV 与 TXT。固定相同的目录和 `--limit` 会选中相同的样本。FLEURS 是读稿语料，要单独用有人工参考的会议室录音评估远场和抢话。用户视频目录里的自动转写不能当作人工 GT。

```sh
cd /workspace/sophi-respeaker
py="$HOME/.local/share/sophi-respeaker/venv/bin/python"
data=test-data/public-asr-zh/fleurs-cmn_hans_cn-test
assets=test-data/algorithm-lab-assets

"$py" algorithm_lab.py asr "$data" --engine cloud --limit 6
"$py" algorithm_lab.py asr "$data" --engine cloud --limit 6 --noise white --snr-db 0 --denoise afftdn
"$py" algorithm_lab.py asr "$data" --engine cloud --limit 6 --noise white --snr-db 0 --denoise rnnoise --rnnoise "$assets/rnnoise_demo"
"$py" algorithm_lab.py vad "$data" --limit 5 --silero-model "$assets/silero_vad_v5.onnx"
"$py" algorithm_lab.py denoise "$data" --limit 4 --rnnoise "$assets/rnnoise_demo"
"$py" algorithm_lab.py array "$data"
```

- ASR 输出 CER（字符编辑距离除以参考字符数）、实时系数 RTF、每条耗时及进程峰值内存。传入 `--show-text` 可以比较逐条文字。CER 在简体化、大小写及格式归一后计分。云端耗时含网络，服务器内存不在峰值中。Whisper 每条调用一次命令，RTF 包含加载模型；两个 Sherpa 选项在整个批次重用模型。
- VAD 在固定种子的普通话加噪样本上比较召回和有标注的静音误报。语音区间内可能有自然短暂停顿，结果属于受控对照。WebRTC 使用原始 mode 2，Silero ONNX 使用 0.5 阈值，两者都没有应用录音台的片段后处理。
- 降噪同时跑波形和转写两个测试。SI-SDR 是已知加噪前音轨的对照，不能代替 CER。两种噪声模拟独立噪声与低频嗡声。
- 阵列使用 24 个方向、真实语音片段和理想圆环，比较生产 GCC-PHAT、全通道对 SRP-PHAT、延时求和。测试给 GCC 加了 180°，这是仿真坐标约定。实机角度需要逐座标定。另跑反射和另一位说话人的条件。

离线模型按下列方式逐个测试。模型由各项目获取并保存在 Pi 本地，权重不提交到 Git。Silero 需要 `onnxruntime`，其余 ONNX 语音模型需要 `sherpa-onnx`。将这些依赖装在实验环境中。

```sh
"$py" algorithm_lab.py asr "$data" --limit 6 --engine whisper \
  --executable /path/to/whisper-cli --model /path/to/ggml-tiny-q5_1.bin
"$py" algorithm_lab.py asr "$data" --limit 6 --engine sensevoice \
  --model /path/to/model.int8.onnx --tokens /path/to/tokens.txt
"$py" algorithm_lab.py asr "$data" --limit 6 --engine zipformer \
  --encoder /path/to/encoder.int8.onnx --decoder /path/to/decoder.int8.onnx \
  --joiner /path/to/joiner.int8.onnx --tokens /path/to/tokens.txt
"$py" algorithm_lab.py diarize /path/to/meeting.wav --segmentation /path/to/pyannote.onnx \
  --embedding /path/to/speaker-embedding.onnx --reference /path/to/speaker-turns.json
```

Zipformer 每次输入 100 毫秒，报告整段 RTF；这还未测实时字幕的首字显示延迟。发言人分段返回起止时间和匿名编号。标注文件是 JSON 列表，每条包含 `start`、`end`（秒）、`speaker`。DER 使用 20 毫秒网格和最佳编号映射，计入漏检、误报和重叠说话，无容差区。

本地摘要和云端都复用录音台的摘要提示词。将 Qwen2.5-1.5B Q4_K_M 加载到 llama.cpp：

```sh
llama-server -m /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8091 --alias qwen2.5-1.5b -t 2 -c 4096
# 在另一个终端执行
"$py" algorithm_lab.py summary test-data/algorithm-lab/summary-fixture.txt
"$py" algorithm_lab.py summary test-data/algorithm-lab/summary-fixture.txt --cloud
```

云端基线使用当前转写/摘要环境变量。比较摘要时查看录音中明确的结论、待办、负责人及日期，并确认无明确日期的事项保持未定。

## Pi 5 首轮实测

这批 JSON 保存在 Pi 的 `test-data/algorithm-lab/`。报告中的模型和样本文件保留在设备上。

| 对照 | 结果 |
| --- | --- |
| WebRTC mode 2 / Silero v5 | 合成噪声下的静音误报率 52.3% / 4.7%，语音召回 82.6% / 83.3%，RTF 约 0.0004 / 0.013。 |
| FFT 降噪 / RNNoise v0.1.1 | 独立噪声的 SI-SDR 中位提升 0.55 / 7.18 dB；低频嗡声是 0.35 / 3.65 dB。 |
| 无降噪 / FFT / RNNoise | 同一组 6 条 0 dB 白噪声用当前云端 ASR 识别，CER 分别为 22.1% / 21.1% / 23.2%。 |
| 阵列 | 反射和另一位说话人条件下，GCC-PHAT（仿真角度校正后）/ SRP-PHAT 中位角度误差 7° / 18.5°。延时求和较单麦在独立噪声下增益约 9.4 dB；加入反射和干扰说话人后约 0.2 dB。 |
| 云端 ASR / Whisper.cpp tiny Q5 | 同一组 6 条干净普通话，CER 19.5% / 35.3%，RTF 约 0.10 / 0.43。后者用 Pi 5 两个 CPU 线程。 |
| Zipformer 14M INT8 | 同样 6 条干净普通话，CER 35.8%，RTF 约 0.064，Pi 5 两个 CPU 线程。 |
| pyannote + ERes2Net + 聚类 | 18 秒、两位声音、四回合的拼接试例 DER 30.4%，RTF 约 0.79。第三回合的说话人归错。这个样本不含重叠。 |
| 云端摘要 | 一个含决策、待办和未定日期的小用例保留了预设的四组要点，耗时约 3.8 秒。 |

SenseVoice INT8 和本地 Qwen2.5-1.5B 的权重未完整下载，记录为待实测。

这些数字来自很小的试验集。它们支持把 Silero 放入下一轮有标注的真实会议对照；RNNoise、SRP-PHAT 和延时求和仍作为可选实验。Pi 的录音台继续使用当前生产配置。

上游：[FLEURS](https://huggingface.co/datasets/google/fleurs)、[Silero VAD](https://github.com/snakers4/silero-vad)、[RNNoise](https://github.com/xiph/rnnoise)、[Whisper.cpp](https://github.com/ggml-org/whisper.cpp)、[SenseVoice](https://k2-fsa.github.io/sherpa/onnx/sense-voice/index.html)、[Zipformer](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/index.html)、[说话人分段](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/index.html)、[Qwen2.5 GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)。

## 房间回录怎么复测

1. 固定麦克风、扬声器位置、播放音量和录音增益。保留播放音源、完整的 8 路原始 WAV、网页的 `/api/state` 快照、播放轮次与使用的代码提交。滚动录音到期会淘汰，需要在试验后及时留档。
2. 给同一段原始音源建参考。可按 `[分:秒] 文本` 存可读稿，同时用 JSON 的 `segments[]` 提供每段 `start`、`end` 和 `text`，时间单位为秒。自动服务生成的初稿需标明来源，人工听校后再作为人工标注。一般语音 ASR 实验使用同名的 WAV 和纯文本 TXT，和这套带时间戳的对照格式不同。
3. 先用能量包络或声学相关性把实录与播放源对齐，排除录音缺口和跨轮片段。先把原音直送当前 ASR，再用同样的源时间范围比较实录的处理方法。这样可以把采集条件造成的差距与候选处理的差异分开。结果需记下采样数、参考字符数、CER、实际请求数和延迟。
4. 复核线上切分时，用快照的 `audio_end` 和样本范围回放正式片段。单独看整轮效果、静音误识别、多人重叠和异常长的幻觉文本。候选参数用不同录音轮次或不同语料再验证。

现役设备的回放样本在 `/workspace/sophi-respeaker/test-data/`。`wang-wenbo-ai-transformation-40612266499.mp3` 的 `.gt.json` 保存时间边界，`.txt` 保存后续修订的自动参考文本，`.live-ab-20261203.json` 保存本轮统计。较早的 `-room-capture.wav` 是另一份录音，做对照前应重新确认是否与参考音源对齐。详细的本轮私有回放与状态快照在 `recordings/.ab-current.uZtbBc/`，只有拿到这些数据的维护人员才能精确复盘。保留或移交时按设备数据权限处理。

| 2026-12-03 实录对照 | 结果 |
| --- | --- |
| 相同 12 段原 MP3 直送 / 六麦增强旧版 | CER 0.6% / 81.6% |
| 同一组 12 段实录的候选处理 | 仅加强音量 78.2%，自适应 FFT 85.9%，RNNoise 94.0%，单麦 92.6%，短段拼接 85.5% |
| 两轮的 23 段对齐实录，含留出片段 | 双滤波复核规则在 5 段采用补写，CER 84.1% → 76.3% |
| 单次完整播放，原正式转写切点 | CER 92.8% → 90.3%，补回 1 段 |
| 两轮实录的 VAD 覆盖 | 用原音的 WebRTC 标记作代理参考，估计覆盖 96.8% / 99.6% |

前四行使用同一段视频的自动参考，最后一行使用语音检测代理标记。这些数字用于比较同一现场固定样本上的变化。真实会议质量还需真人、不同距离、不同摆位与不同房间的独立标注样本。

若要在使用 systemd 的设备上让云端对照继承线上配置，可以选在录音空闲时从项目根目录运行：

```sh
py="$HOME/.local/share/sophi-respeaker/venv/bin/python"
systemd-run --user --wait --pipe --collect \
  --property="WorkingDirectory=$PWD" \
  --property="EnvironmentFile=$HOME/.config/sophi-respeaker/providers.env" \
  "$py" algorithm_lab.py asr test-data/public-asr-zh/fleurs-cmn_hans_cn-test --engine cloud --limit 6
```
