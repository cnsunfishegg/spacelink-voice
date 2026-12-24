# Spacelink Voice v6.4 已实现功能总结

本项目将 **FoloToy AI Passport / Spacelink（ESP32-C3，8 MB Flash，无 PSRAM）** 改造成了一台支持**跨网随身远程控制、双向中英语音交互、屏幕阅读 AI 回复、无线防变砖 OTA 升级、三端跨平台与多 AI 助手协同**的口袋硬件控制器。

---

## 一、核心硬件与安全基线

- **受保护分区零破坏**：严格保留出厂 `nvs@0x9000`（24 KB）和 `cardid@0x356000`（16 KB），不覆盖、不迁移设备身份信息，并配有完整出厂备份与一键还原脚本 `restore_factory.sh`。
- **深度内存优化**：将 LVGL 9.6 静态池优化至 20 KB、关闭冗余 Wi-Fi IRAM 缓存并启用 mbedTLS 动态缓冲，在无 PSRAM 的 ESP32-C3 上同时承载 LVGL 界面、WPA2-Enterprise TLS 握手、SoftAP 网页配网、32 KB 音频缓冲和无线 OTA 后，运行期仍保有 **80–110 KB 空闲堆内存**。
- **随身续航管理**：电池模式下闲置 **30 秒自动息屏**；按键、收到 AI 回复/审核、AI 思考中、朗读或配网/OTA 期间自动唤醒并保持常亮。

---

## 二、网络与随身远程控制

1. **三模无缝传输 + VPS 多电脑实时路由切换（`vps/spacelink_router.py`）**
   - 协议采用 `SLV1` 二进制帧 + `CRC16-CCITT` 校验（音频上行）与 UTF-8 文本指令流（状态/页面/TTS/OTA 下行）。
   - 支持 **USB 直连 / 公网 VPS 多机路由 / 局域网 UDP 自动发现**；配置 VPS 后默认优先走 VPS 路由，随时随地跨网直控多台电脑，离线时自动回退局域网直连。
   - **多用户严格隔离 + 一卡多控（`users.json` + `vps/manage_users.py`）**：支持多人共用一台 VPS 而**互不可见、互不串台**——路由器通过 `/opt/spacelink-router/users.json` 为每人分配独立的 32 位 `auth_token` 与专属后端端口池（启动校验禁止不同用户复用 token 或端口），首帧 `PKT_AUTH` 恒定时间匹配后将卡片严格锁定在**本人名下的电脑**，并向后端重放认证帧由目标机 `voice_daemon.py` 二次鉴权（双层纵深隔离）；同时支持 `SIGHUP` 热重载配置与踢出吊销会话，且完全向下兼容旧版单人 `auth_token` 模式与现有 v6.4 固件。
   - **设备端一键切机（绝不误串台）**：在主界面 **长按右侧中键（`DOWN`）** 发送 `PKT_TARGET_NEXT (0x0D)` 仅在**本人名下**的目标电脑间手动切换（单机用户保持锁定本机），顶部状态栏实时显示 **`VPS:MAC` / `VPS:LNX` / `VPS:WIN`**；若目标电脑休眠或离线，路由器绝不偷偷切到别的电脑，而是明确显示 **`VPS:MAC-OFF`** 与红字提示，并在原机唤醒后 5 秒自动恢复连接。
   - **高延迟跨境 0 丢帧音频流（v6.3）**：固件 lwIP TCP 收发窗口扩大至 **16 KB**，并将 I2S 采集与网络发送拆分为双线程异步架构（零额外内存复用 32 KB / 1.024 秒环形缓冲），跨境 VPS 录音实现 **100% 满帧 0 丢包**，无线 OTA 速度同步翻倍（~23 KB/s）。
   - 所有 TCP / VPS 连接强制校验 **32 位随机 `auth_token`**（`PKT_AUTH` + `hmac.compare_digest`），路由器验权通过后自动向目标后端重放认证帧。

2. **4 槽智能多 Wi-Fi（含校园网 802.1X `eduroam`）**
   - 3 组普通/开放/热点 Wi-Fi 槽（家庭、手机热点、自动同步槽）+ 1 组 **WPA2-Enterprise 802.1X** 槽（支持 `EAP-TTLS + MSCHAPv2`、`PEAP`、`EAP-TTLS + PAP`，已实测连通高校 `eduroam`）。
   - 自动执行 2.4 GHz 主动扫描并优先连接信号最强的已存网络，带重连退避与断线原因诊断（`SLV:NET?`）。

3. **插线即共享 Wi-Fi（Plug-to-Share）与防误覆写 Token 保护**
   - 卡片插上已运行后台的 Linux / Windows 电脑 USB 后，1 秒内自动把电脑当前连着的 Wi-Fi（含 `eduroam` 802.1X 或普通热点）同步进卡片 NVS（仅在内存传输，绝不打印或落盘密码）。
   - 为防止多人环境下借用他人电脑 USB 充电时意外覆写个人密钥，后台默认**不再**自动推送 `SLV:AUTH:`（需使用 `host/provision_remote.py` 显式配对，或手动传入 `--sync-auth-usb`）。
   - 联网成功后左上角变为绿色 **`USB+WIFI`**，拔线即可无缝保持 Wi-Fi 在线。

4. **内置手机配网模式（SoftAP + Captive Portal）**
   - **双击右侧中键（`DOWN`）** 启动免密热点 `Spacelink-Setup`（`192.168.4.1`），内置 UDP 53 端口 DNS 劫持与 HTTP 服务端（`firmware/main/wifi_portal.c`）。
   - iPhone / Android 连上后自动弹出中文配网网页，实时扫描周围 2.4 GHz Wi-Fi 列表，支持保存普通 Wi-Fi / 热点或校园网 802.1X，保存后自动关闭热点并连接新网络（3 分钟超时自动退出，按任意键可随时取消）。

---

## 三、双向 AI 语音与交互体验

1. **高精度中英双语语音识别（`host/asr_engine.py`）**
   - 前端音频处理：去直流偏置 + 80 Hz 高通去按键/衣袋杂音 + 智能 AGC 增益（低音量语音清晰拉升）+ 首尾 160 ms 静音缓冲防吞字。
   - 默认引擎：**`faster-whisper-small`（CTranslate2 int8 量化 + AVX-512 VNNI 加速）**，内置 Silero VAD 防静音幻觉、简体中文与技术词热词提示（`Wi-Fi`、`eduroam`、`OTA`、`VPS`、`SSH`、`GitHub`、`Spacelink`、`AI Passport` 等），同时支持切换最高精度 `whisper-turbo`（`large-v3-turbo`）和极速 `sensevoice`。

2. **先审后发（Review）与四模式切换（含 `AI BG` 无感后台直连，v6.4）**
   - 默认 **`REVIEW`（先审后发）**：说完后识别结果先渲染成中文清晰草稿显示在卡片屏幕上，确认无误短按 `OK` 发送，长按 `OK` 重说，短按 `UP` 取消。
   - 长按 `UP` 可在 **`REVIEW`（先审后发） / `DIRECT`（直接粘贴不回车） / `INSTANT`（说完直接发送） / `AI BG`（紫色，后台直连 AI）** 之间循环切换并持久化到 NVS。
   - **`AI BG` 后台直连模式（`host/bg_ai.py`）**：无论当前在桌面、看视频还是锁屏，确认后直接静默调用 `agy`（Linux）/ `codex --ephemeral`（macOS）/ `claude --no-session-persistence`，**不弹窗口、不占剪贴板、不抢鼠标焦点、用完即扔不落盘**，结果直接传回卡片显示并朗读。

3. **AI 实时思考 / 执行状态显示（智能防误触 + 仅限卡片触发）**
   - 仅当**通过卡片向 AI 提问**时才回传思考状态与回复（用电脑键盘打字问 AI 时卡片保持安静不打扰）；给微信/浏览器/备忘录等非 AI 软件发消息时自动跳过 `THINK`。
   - 卡片实时显示紫色 `THINK Xs` / 蓝色 `WORK Xs` 及工具进度，随时可短按 `UP` 秒退，并带 12 秒自动超时兜底。

4. **卡片高清中文回复翻页显示（`host/reply_renderer.py`）**
   - 电脑端自动清理 Markdown 并渲染为 `224×248` 2-bit 抗锯齿位图（Linux Noto CJK / macOS PingFang / Windows 微软雅黑），RLE + Base64 压缩后按页下发。
   - 卡片端自研 LVGL 9.6 逐行流式解码器（静态画布 13.9 KB + 448 B 行缓冲），零动态大图内存开销。

5. **防卡顿神经网络语音朗读（`host/tts_streamer.py` + 32 KB 环形缓冲）**
   - 电脑端使用 `edge-tts`（`zh-CN-XiaoxiaoNeural`）+ **后台多线程预合成队列**（消除句间等待）+ 防溢出平滑限速；
   - 卡片端升级为 **32 KB（2.05 秒）无锁环形缓冲 + 320 ms 起播预缓冲**，通过 G.711 μ-law 16 kHz 流式播放，自适应兼容 v5/v6 缓冲大小（`FLAG_BIG_TTS_BUF`），跨公网 VPS 也能流畅朗读；短按 `UP` 一键切换静音/朗读，说话自动打断播报。

---

## 四、无线双槽 A/B OTA 升级（防变砖）

- **双槽布局**（`firmware/partitions.csv`）：`factory`（保底）+ `ota_0`（2.31 MB）+ `ota_1`（2.31 MB），完全绕开 `nvs` 与 `cardid`。
- **端到端加密无线升级**：复用已鉴权的 Wi-Fi / VPS / USB 通道（`SLV:O0`/`OC`/`OS`/`OE`/`OA`），48 KB 分窗确认（`PKT_OTA_ACK`）+ 卡片端整包 **SHA-256** 校验 + 屏幕实时进度条，已实机完成跨公网 VPS 从 `factory` 到 `ota_0` 的完整 OTA 升级闭环。
- **自动防变砖回滚**：开启 `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y`，新固件启动稳定运行 6 秒后自动确认有效；异常崩溃重启自动回滚上一可用分区。
- **一键推送工具**：`ota_upgrade.sh` / `host/ota_push.py` 通过本机 `127.0.0.1:18767` 直接推给在线卡片，无需停止后台服务。

---

## 五、三端跨平台与多 AI 助手协同

- **全三端系统支持**（`host/platform_io.py`）：
  - **Linux**：`xclip` + `xdotool`（自动区分终端 `Ctrl+Shift+V` 与 GUI `Ctrl+V`）+ `notify-send` + `nmcli` 自动共享 Wi-Fi + `systemd --user` 常驻自启（`spacelink-voice.service` / `spacelink-tunnel.service`）。
  - **macOS**：`pbcopy` + `osascript`（`Cmd+V` + Return）+ 苹方字体 + `/dev/cu.usbmodem*` 自动识别 + `install_macos.command` 一键启动。
  - **Windows**：纯 Win32 `ctypes` 剪贴板与按键模拟（零额外依赖）+ 微软雅黑字体 + `netsh` 自动共享 Wi-Fi + `pyserial` VID `0x303A` 自动识别 + `install_windows.bat` 一键启动。
- **多 AI 助手实时监听**（`host/agent_watcher.py`）：
  - 同时监听 **Google Antigravity**、**OpenAI Codex（CLI / App `~/.codex/sessions/**/rollout-*.jsonl`）** 与 **Claude Code**，哪个活跃就自动同步其思考状态、正文回复与朗读到卡片。

---

## 六、按键操作速查（右侧三颗键，从上到下）

| 按键 | 主界面（待机 / 录音） | 审核界面（CHECK） | 回复阅读界面（AI） | 配网界面（WIFI SETUP） |
|---|---|---|---|---|
| **上键 `UP`** | 短按：静音/朗读切换（思考中按可秒退 `THINK`）<br>长按：切四模式（`REVIEW`/`DIRECT`/`INSTANT`/`AI BG`）<br>双击：重看上一条回复<br>录音中短按：取消录音 | 短按：取消发送 | 短按：上一页（第 1 页切换静音/朗读）<br>长按：返回主界面 | 按下松开：退出配网 |
| **中键 `DOWN`** | 单击：免提录音开始/结束<br>**双击：开启 `Spacelink-Setup` 手机配网**<br>**长按：VPS 模式下切换目标电脑（`MAC`/`LNX`/`WIN`）**；本地模式下切麦克风增益（LOW/MID/HI） | 单击：多页翻页 / 单页重录 | 短按：下一页<br>长按：切换静音/朗读 | 按下松开：退出配网 |
| **下键 `OK`** | 按住说话，松开识别（免提中单击结束） | 短按：确认发送<br>长按：放弃并重新按住说话 | 按住：打断朗读并直接语音回复 | 按下松开：退出配网 |
