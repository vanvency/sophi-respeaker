# 设备运维

## 现役环境

以下配置已在 `pi-179` 核对。参考日期为 2026-12-03。移机时按新设备的用户名、工作目录和声卡核对配置。

| 项目 | 当前值 |
| --- | --- |
| 硬件与系统 | Raspberry Pi 5 8 GB、Seeed ReSpeaker 六麦圆形阵列、Debian 13 arm64 |
| 已验证内核 | `6.18.50+rpt-rpi-v8` |
| 用户和权限 | `pi`，有 `audio`、`gpio`、`spi` 组权限 |
| Git 工作目录 | `/workspace/sophi-respeaker`，跟踪 `origin/master` |
| Python | `~/.local/share/sophi-respeaker/venv/bin/python`，3.13.5，虚拟环境可读系统 Python 包 |
| 应用服务 | `systemctl --user` 管理 `sophi-respeaker.service`，网页端口 8080 |
| 采集设备 | `plughw:CARD=seeed8micpio,DEV=0`，应用端 48 kHz / S32_LE / 8 路 |
| 设备外配置 | `~/.config/sophi-respeaker/providers.env` 和可选的 `~/.config/sophi-respeaker/summary.json` |
| 硬件时钟服务 | 系统级 `seeed-codec-heartbeat.service`，已启用开机启动 |

`seeed8micpio` 是 PIO 采集路径，硬件以 16 kHz 提供 8 路，ALSA 的 `plughw` 转成应用要求的 48 kHz。`seeed8micvoicec` 用于编解码器控制和时钟。心跳服务会在后者持续打开 16 kHz、8 路输入，这是正常状态。应用和手工录音应使用前者的稳定卡名。实际语音是 ALSA 第 3–8 路。第 1–2 路用于回环，在现役录音条件下通常近静态。

## 登录后恢复录音台

现役应用单元是 `systemd-run` 创建的临时服务，且 `Linger=no`。设备重启后需要在 `pi` 的登录会话内重新创建服务。只需重启现有单元时用 `systemctl --user restart sophi-respeaker`，先按下文保存正在录音的会话。[systemd-run 手册](https://www.freedesktop.org/software/systemd/man/257/systemd-run.html)

如果 `systemctl --user status sophi-respeaker` 显示单元不存在，按现役路径重建：

```sh
test -r "$HOME/.config/sophi-respeaker/providers.env" &&
systemd-run --user --unit=sophi-respeaker \
  --property=WorkingDirectory=/workspace/sophi-respeaker \
  --property=Restart=on-failure \
  --property="EnvironmentFile=$HOME/.config/sophi-respeaker/providers.env" \
  "$HOME/.local/share/sophi-respeaker/venv/bin/python" /workspace/sophi-respeaker/app.py

systemctl --user status sophi-respeaker
curl -fsS -o /dev/null http://127.0.0.1:8080/api/state
```

启动服务后录音台处于待机状态。在网页或用设备按键开始一次测试录音，确认六路电平和字幕都在更新。

### 可选的开机启动配置

如需设备开机后自动提供网页，将以下内容保存为 `~/.config/systemd/user/sophi-respeaker.service`。这个模板尚未切换到现役设备。已有 `30-providers.conf` 若仅重复同一个 `EnvironmentFile`，可保留。将路径按目标设备调整后，先运行 `systemd-analyze --user verify "$HOME/.config/systemd/user/sophi-respeaker.service"`。

```ini
[Unit]
Description=Sophi ReSpeaker meeting recorder

[Service]
Type=simple
WorkingDirectory=/workspace/sophi-respeaker
EnvironmentFile=%h/.config/sophi-respeaker/providers.env
ExecStart=%h/.local/share/sophi-respeaker/venv/bin/python /workspace/sophi-respeaker/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
```

选在无人使用时切换。先停止录音、等队列清空并保存会话状态，再停止正在运行的临时单元。之后执行 `systemctl --user daemon-reload`，确认 `systemctl --user show sophi-respeaker -p Transient -p FragmentPath` 返回 `Transient=no` 且路径指向刚写入的文件。用 `sudo loginctl enable-linger pi` 保证开机创建用户管理器，再用 `systemctl --user enable --now sophi-respeaker` 启动并加入开机启动。重启验证时，先确认心跳服务、ALSA 和 8080，再录一小段。若单元仍显示临时文件，等临时单元卸载后再加载持久单元，避免同时启动两个进程。[loginctl 手册](https://www.freedesktop.org/software/systemd/man/257/loginctl.html)

## 在准备好的 Pi 上恢复应用

设备接好阵列、ALSA 能识别两张卡后，再准备应用 Python 环境。以 Raspberry Pi OS 对应仓库的 Python 3.13 环境为例：

```sh
sudo apt install git build-essential python3-dev python3-venv python3-flask \
  python3-numpy python3-rpi-lgpio python3-spidev alsa-utils ffmpeg curl
cd /workspace/sophi-respeaker
venv="$HOME/.local/share/sophi-respeaker/venv"
python3 -m venv --system-site-packages "$venv"
"$venv/bin/python" -m pip install -r requirements.txt
"$venv/bin/python" -m unittest discover -q
```

新设备先把仓库检出到工作目录。按[服务配置](providers.md)创建权限为 `600` 的环境文件并填入获准使用的服务凭据。`RESPEAKER_DEVICE` 要取实际采集卡名。应用使用 Flask、NumPy、GPIO 和 SPI 的系统包。`requirements.txt` 只列虚拟环境另装的包。请保留使用 `RPi.GPIO` 接口且支持 Pi 5 的 `python3-rpi-lgpio`。单独安装旧版 `RPi.GPIO` 可能覆盖这一模块。

### 更换系统镜像或内核

PIO 和 codec 驱动位于项目仓库之外。pi-179 上保留了源码副本 `~/.local/share/sophi-respeaker/respeaker-6mic-pi5-main` 和 `~/.local/share/sophi-respeaker/seeed-voicecard-pi5`，这两份目录没有 Git 元数据。现有模块针对表中内核构建。换内核前应备份可用镜像、驱动源码和配置，再用目标内核对应的 headers 核对构建。完整的空白镜像重装仍需在维护窗口另行验证。[PIO 驱动及安装说明](https://github.com/avisual/respeaker-6mic-pi5) · [codec 分支](https://github.com/avisual/seeed-voicecard/tree/pi5)

现有镜像的恢复要点：

- `/boot/firmware/config.txt` 包含 `dtoverlay=seeed-8mic-pi5` 与 `dtoverlay=spi0-2cs`。阵列 LED 使用 BCM5 供电控制以及 SPI0 CE1，按键使用 BCM26。
- `/etc/modules-load.d/seeed-voicecard.conf` 和 `/etc/modules-load.d/snd-pio-tdm.conf` 加载 `snd-soc-seeed-voicecard`、`snd-soc-ac108` 和 `snd-pio-tdm`。保存时钟服务 `/etc/systemd/system/seeed-codec-heartbeat.service` 和 `alsactl store` 写入的混音器状态。
- 声卡或 LED 异常时先查 `arecord -l`、`ls -l /dev/spidev0.1` 和 `systemctl status seeed-codec-heartbeat`。用 `/usr/sbin/modinfo -F vermagic snd_pio_tdm` 对照 `uname -r`，用 `journalctl -k -b` 查看探测或模块加载错误。

## 发布、留档和回滚

1. 在项目目录检查 `git status --short --branch`，用 `git fetch origin` 确认要发布的提交。修改 Python、采集参数或静态文件时，先确认无人开会。网页静态资源直接从工作目录读取，更新文件后下一次请求就可能用到新版本。
2. 有录音时，从网页或 `curl -fsS -X POST http://127.0.0.1:8080/api/stop` 正常停录。在页面等最后一段正式转写完成，并确认采集子进程退出、准备队列和 ASR 队列清空且无进行中的请求和摘要。然后保存状态。页面最多保留 100 条正式转写，新会话或服务重启会重置页面历史。

   ```sh
   cd /workspace/sophi-respeaker
   umask 077
   handoff_snapshot="recordings/session-$(date -u +%Y%m%dT%H%M%SZ).json"
   curl -fsS http://127.0.0.1:8080/api/state -o "$handoff_snapshot"
   chmod 600 "$handoff_snapshot"
   ```

3. 记录 `git rev-parse HEAD`，再在 `master` 上执行 `git merge --ff-only origin/master`。冲突或有本地未提交改动时先处理工作区。运行 `"$HOME/.local/share/sophi-respeaker/venv/bin/python" -m unittest discover -q`，以及 `git diff --check`。
4. 运行 `systemctl --user restart sophi-respeaker`。确认 `/api/state` 可以读到，重新开始试录并停止一遍。核对正式转写、手动总结、麦克风电平、队列、失败计数和原始 WAV。如果自动摘要在使用中，还要验证完整一个配置窗口。
5. 线上回归时保留现场状态，优先对问题提交做 `git revert` 并按同一路径发布。紧急切回已验证代码时，可以在工作区无未提交改动、录音已保存后执行 `git switch --detach <已验证提交>`，再重启验证。记录临时运行版本，之后回到 `master`。无需改写远端历史。

`recordings/rolling/` 按容量滚动保存原始 8 路 WAV，默认上限 2 GiB。`recordings/spool/` 是待转写片段和临时单声道文件，处理完会清理。`recordings/` 下另存的快照、实验副本由操作者管理，滚动容量不计算它们。`test-data/` 保存本地评测音频与标注，模型另存于 `~/.local/share/sophi-respeaker/algorithm-lab-assets/`。交接时按设备数据权限单独备份必要数据。[ASR 评测文件规范](asr-dataset.md)

## 按症状排查

| 症状 | 先检查 |
| --- | --- |
| SSH 连接超时 | 对照 `ssh -v pi@pi-179` 与设备管理员提供的实际地址。检查本机和 WSL 的解析、路由及 22 端口连通性。若 OpenSSH 报 `Permission denied` 读取 `~/.ssh`，先用 `ls -ld ~/.ssh` 核对登录用户是否拥有和能访问该目录。接手人使用自己的公钥。 |
| 页面打不开 | `systemctl --user status sophi-respeaker`、`journalctl --user -u sophi-respeaker -n 80 --no-pager`、`ss -ltn` 和本机 `/api/state`。有桌面登录与 SSH 登录时，使用同一个 `pi` 用户管理服务。 |
| 电平不动、ALSA busy | `arecord -l` 查两个卡名，核对心跳；`fuser -v /dev/snd/*` 查占用者。心跳占用 codec 卡属预期。手工录音前从页面停录并等 PIO 卡释放。 |
| 部分文字缺失、字幕套话或转写延迟 | 按 `speech_segment → audio_prepare → asr_request → asr_retry` 追踪同一片段，查看 `capture_diagnostics`、`prepare_depth`、`asr.queue`、`asr.failed` 和 `asr.deferred`。对同一语句比较原音直送与房间实录，详见[算法对照](algorithm-lab.md)。 |
| ASR 正常、总结失败 | 在有正式转写的同一会话点手动总结。按[服务配置](providers.md)检查 `LLM_BASE_URL`、`LLM_MODEL`、网络和凭据。系统只把最近保留的正式转写发送给摘要服务。 |
| 录着录着原始 WAV 不见了 | 先看 `storage.bytes`、`storage.limit`、`storage.evicted`。滚动文件会逐个淘汰，要做长会复盘时须提前另存。 |

仅在无会议且 PIO 卡已释放时进行硬件检查。录一段授权测试语音后，检查 WAV 的格式和长度：

```sh
umask 077
sample=$(mktemp --suffix=.wav)
arecord -D plughw:CARD=seeed8micpio,DEV=0 -f S32_LE -r 48000 -c 8 -d 5 -t wav "$sample"
ffprobe -v error -show_entries stream=codec_name,sample_rate,channels,duration "$sample"
```
