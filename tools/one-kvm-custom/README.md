# one-kvm 定制版重建（2026-11-25）

> **权威源码/补丁/构建目录 = 本仓库 `/root/Repositories/opensource/One-KVM`**（构建机 test-612 同路径）。
> 分支 `custom/v261101`；所有定制补丁脚本统一放在 `tools/one-kvm-custom/`，不再保留根目录散落副本。
> 由 `/root/a7z/one-kvm-clean` 迁移而来，基线提交 `ab8cf21`，含 http_redirect / RTP-Info 等全部定制。
> 打包脚本：`/root/Repositories/opensource/One-KVM/tools/package-custom-deb.sh`，`ONE_KVM_ROOT` 默认指向仓库根目录。


原来的定制源码（6.12 `/root/One-KVM` 分支 `perf/yuyv-csc`）在 11-21 清理磁盘时被删，
无快照、无远端，二进制已 strip，**源码不可恢复**。这里记录从上游重建的过程，只保留
用户明确要求的两项定制：

| 功能 | 状态 |
|---|---|
| **帧率修复**（0.2.9 帧率减半 / 1080p60 跑不满） | ✅ 已重建 |
| **实时帧率显示**（采集层计数，所有采集卡通用） | ✅ 2026-12-02：在 V4L2 出队处统计 `capture_fps`（共享管线 + RKMPP DMA 管线），`/api/stream/status` 下发；控制台每秒轮询，实际帧率显示采集值，非 MJPEG 模式另显示「编码帧率」。不再依赖浏览器 `getStats`，也不需要跳过重复帧。6.61 实测 1080p60：`capture_fps` 60.1~60.7，UI 显示 60.22fps |
| **重新登录提示**（会话被挤掉/过期时弹框） | ✅ 已重建 |
| **OTG 虚拟网卡置顶**（Windows 报「代码 10」） | ✅ 已进源码（原来只有部署脚本里的补丁） |
| **NCM 识别不出来**（Windows 未知设备） | ✅ 补 WINNCM 描述符 + **按模式错开 idProduct**（Windows usbflags 缓存，见下） |
| **ECM 的 IAD 声明** | ✅ 三种模式都写 0xEF/0x02/0x01（Windows 仍无 ECM 驱动，属系统限制） |
| **OTG 网卡「速度 0 bps」**（Windows） | ✅ bind 后立刻 `ip link set up`，赶在主机查询之前出 carrier |
| **控制台大黑边**（没画面时一块黑底 / 刷新黑框跳动） | ✅ 已重建（10-31 前端原件） |
| **「连接失败」全屏黑蒙版**（没画面时一块大黑框） | ✅ 去掉 `bg-black/85`，改 slate 透明风格（与加载面板一致） |
| **去掉 TURN 中继**（用户已打通网络仍被中继，流量巨大） | ✅ 2026-12-02：后端 `/webrtc/ice-servers` 不再下发 TURN、设备侧 PeerConnection 忽略 TURN；设置页删除 TURN 输入框；前端把 `10/8`、`172.16/12`、`192.168/16`、`100.64/10`（Tailscale 等）、`169.254`、`.local` 一律识别为直连场景（host 候选）。**2026-12-02 已在 6.61 实机验证**：局域网访问时前端日志 `private/overlay host -> host candidates only`，WebRTC `connecting -> connected`，`/api/webrtc/status` 会话 connected；接口仍返回 STUN 但前端对私有地址直接忽略（`custom12020526`） |
| **TURN 恢复为用户可配（默认不预装）** | ✅ 2026-12-03：设置页恢复 TURN 服务器/用户名/密码；`/api/webrtc/ice-servers` 与设备侧 PeerConnection 按配置使用 TURN。部署脚本里的默认 `turn:runyf.cn:3479` 已清空；用户有能力可自行搭建填写。 |
| **WebRTC host-only 独立选项**（2026-12-03 最终语义） | 新增第四种传输 `host`：不请求 STUN/TURN、不生成 TURN 候选、丢 `.local` 候选，只走 host 直连。**原生 WebRTC 恢复自己的默认行为**：不再识别 192.168/10/172.16/100.64 等网段，始终按配置使用 STUN/TURN；想避免中继就选 host-only 或清空 TURN。`auto` 等同于原生 WebRTC。标签统一英文：`WebRTC host-only` / `Direct H.264`。补丁：`patch-webrtc-host-mode.py` → `patch-webrtc-host-mode2.py` → `patch-host-mode-semantics.py`。实测 6.68（100.64.0.106）：原生模式日志 `ICE servers loaded from API: 1`，host 模式日志 `host-only mode: no STUN/TURN`，两者都 `connecting -> connected`、1080p 出画；`auto` 与原生一致。 |
| **H.264 直连（WebSocket + WebCodecs）** | ✅ 2026-12-02：新增 `/api/ws/video`，把共享编码管线的 H.264 Annex-B 帧直接推给浏览器，前端 `VideoDecoder` 解码到 canvas。私有/overlay 地址自动走直连（不建 WebRTC），解码失败自动回落 WebRTC；HID 自动走 WebSocket 回退通道。**6.61 实测**：Edge 下 1920×1080 出画面，键鼠正常（目标机测试页计数 1 次）。文件：`src/web/video_ws.rs`、`web/src/composables/useH264Direct.ts`、ConsoleView 集成。**音频**复用 `/api/ws/audio`（Opus，`unifiedAudio.switchMode('ws')`），直连模式下播放正常；顶部状态条 fps 回填为解码实际帧率，详情里显示 Bitrate；解码队列阈值 3 帧（约 50ms@60fps）。**2026-12-02 二次修复**：直连时 `getActiveVideoElement()` 改为返回 canvas（原来返回隐藏的 `<video>`，宽高为 0，导致绝对鼠标坐标算不出来、鼠标不动），实测目标机坐标随浏览器移动；视频配置面板拆成「视频模式（MJPEG / WebRTC / 直连 H.264）+ 编码器（H.264/H.265…）」。**WebTransport（QUIC）**：新增 `src/web/wt_video.rs`，udp :443 起 wtransport 端点，自签 ECDSA P-256 证书（2 周有效），浏览器用 `serverCertificateHashes` 校验（无需装 CA）；`/api/transport/cert-hash` 返回证书哈希、`/api/transport/wt-token` 签发一次性 token；视频帧按 1100 字节分片走 datagram，客户端重组后交给同一个 WebCodecs 解码器；WebTransport 失败自动回退 WebSocket。6.61 实测 Edge：会话 `webtransport: session 0 streaming`，1080p 59.8fps。**2026-12-03 修复直连无声音**：连接成功后原来无条件 `switchMode('webrtc')`，会把刚建立的 `/api/ws/audio` 立刻断开；现在直连分支保持 ws 音频。另外 `useAudioPlayer.connect()` 不再 `await resume()`（无手势时会一直 pending，导致 WS 建不起来）。6.68 实测：音频 WS 持续连接、约 50 包/秒，点击音量后 AudioContext 为 running |
| **编码器目录全量展示** | ✅ 2026-12-02：`/api/stream/codecs` 的 `backends` 改为静态目录（VAAPI/NVENC/QSV/AMF/RKMPP/V4L2 M2M/Allwinner VE/Software）并带 `available` 标记；前端「编码器」下拉按 编码器×后端 全量列出，不可用的置灰并标注「当前平台不可用」；选中可用项会同时切换后端（`config.stream.encoder`）。v4l2m2m 探测改为**默认开启**（`ONE_KVM_V4L2M2M_ALLOW=0` 才关闭），不再需要环境变量。**2026-12-02 再调整**：后端目录按 CPU 架构过滤（aarch64 → RKMPP/V4L2 M2M/Allwinner VE/Software；x86 → VAAPI/NVENC/QSV/AMF/Software），不再在 ARM 上出现 x86 后端；**首页**视频配置的编码器下拉只列当前可用的组合，**设置页**展示架构相关的完整后端（含暂不可用）。**2026-12-02 简化**：首页编码器列表改为跟随设置页选定的后端——设置 `auto` 时按编码器各列一条（不再每条带「自动」徽标），设置具体后端（如 RKMPP）时只列该后端支持的编码器并显示后端徽标；不可用项不再列出。实测：设置 RKMPP 时首页仅剩 `H.264 / WebRTC RKMPP`。切到 **MJPEG 模式时隐藏「编码器」下拉**（实测 MJPEG 下页面不再出现「编码器」，切回直连/WebRTC 恢复）。**音频通道切换修复**：离开 WebRTC 音频模式时强制静音 `<video>` 元素（原来只断开 WS，旧 WebRTC 音频继续播放，导致两路声音叠加）；`setVolume`/`setMuted`/`setWebRTCElement` 也只在 WebRTC 模式下允许解除静音。 |
| **HTTP→HTTPS 跳转**（开了 HTTPS 后 http 端口打不开） | ✅ 已做：新增 `web.http_redirect` 开关（默认开），http 端口 301 到 https |
| **默认 80/443 + 默认开 HTTPS**（开箱即用） | ✅ 已做：新装即 `https://IP`，http 自动跳转 |
| **视频配置帧率下拉框空** | ✅ 已修（异步加载竞态 + 当前值不在列表里时也显示） |
| 无信号彩条 | ❌ 不要了 |
| 静态画面跳过 | ❌ 试过配置开关版，高分辨率下有问题，2026-11-25 撤掉（`patch-static-skip-config.py --revert` 可逆） |
| 连接中加载画面 / 外观自定义 | ❌ 不要了 |
| 静态画面跳过 `ONE_KVM_SKIP_STATIC` | ❌ 不要了（部署脚本里的环境变量会被忽略，无副作用） |
| YUYV→NV12 libyuv 实验补丁 | ❌ 本来就没有收益 |

## 重建步骤（构建机 6.12）

```bash
# 1. 上游源码（v261101 = 0.2.9）
git clone https://github.com/mofeng-git/One-KVM /root/One-KVM
cd /root/One-KVM && git checkout v261101

# 2. 打补丁（幂等，重复跑会 SKIP）
python3 tools/one-kvm-custom/patch-frame-rate.py  /root/One-KVM
python3 tools/one-kvm-custom/patch-relogin.py     /root/One-KVM
python3 tools/one-kvm-custom/patch-otg-net-first.py /root/One-KVM
python3 tools/one-kvm-custom/patch-console-ux.py  /root/One-KVM

# 3. 前端（rust-embed 把 web/dist 编进二进制，必须先构建）
cd web && npm ci && npm run build

# 4. 交叉编译镜像（原来的 cross-custom-one-kvm 已随清理删除，需重造）
cd /root/One-KVM
docker build -f build/cross/Dockerfile.arm64 \
  --build-arg CHINAMIRRO=1 --build-arg GH_PROXY=https://ghfast.top/ \
  -t cross-custom-one-kvm:aarch64-unknown-linux-gnu-17a5a .

# 5. 编译（run-docker-build.sh 用现成的 cross 镜像，带 rkmpp feature）
bash run-docker-build.sh
# 旧文档里的 /root/build-manual.sh 已随清理删除；等价命令：
# docker run --rm -v /root/Repositories/opensource/One-KVM:/project -v /root/.cargo:/root/.cargo -w /project \
#   cross-custom-one-kvm:aarch64-unknown-linux-gnu-17a5a \
#   bash -lc "cargo build --release --target aarch64-unknown-linux-gnu --features rkmpp"

# 6. 打 deb（注入 build-info.txt + skip-static 兜底 drop-in）
bash /root/package-custom-deb.sh
```

## 补丁说明

### patch-frame-rate.py

1. `src/video/pipeline/shared.rs`：订阅者通道 `mpsc::channel(1)` → 可调 `ONE_KVM_FRAME_QUEUE`（默认 3）。
   通道满时 `try_reserve_owned()` 失败，采集循环就整帧丢弃且不编码 —— 帧率恰好减半
   （1080p30 实测 15.5fps）。改后 29.8fps。
2. `src/video/capture/linux.rs`：DMA 路径每帧 EXPBUF 重新导出 dma-buf → 打开时导出一次、每帧只 dup。
   1080p60 实测 41.9 → 59.7fps、CPU 76.8% → 44.4%。回退开关 `ONE_KVM_DMABUF_REUSE=0`。

### patch-relogin.py

- 新增 `web/src/composables/useSessionGuard.ts`：全局会话状态 + 每 5 秒轮询 `/api/auth/check`
  （WebSocket 不会因会话撤销断开，必须主动探测）。
- `web/src/api/request.ts`：401 且文案是 `session expired` / `logged in elsewhere` 才通知，
  单纯未登录不弹（否则登录页被误判）。
- `web/src/App.vue`：遮罩对话框（标题 + 说明 + 「重新登录」按钮）。
- `web/src/views/LoginView.vue`：登录成功后收起。

**2026-12-02 修复**（`patch-session-notify.py`）：

- 轮询原来把**任何 401** 都当会话结束，冷启动/未登录/主动退出也会弹框；
  现在用 sessionStorage 标记「本标签页建立过有效会话」，只有 200 → 401 才算。
- 弹窗保持原来的全屏对话框（用户要求不要改样式）；提示一次后清掉标记，
  **按 F5 刷新后不再弹**，落到登录页直接输账号密码即可。
- 单纯未登录静默跳登录页。路由守卫、登录/退出统一维护该标记。
- 点弹窗里的「重新登录」跳到登录页后，路由守卫原先会按过期的 `authStore.isAuthenticated`
  重新打“有效会话”标记，导致登录页又弹一次；现在标记只由登录成功、`auth/check` 200、
  退出登录这三种真实事件维护。
- 6.61 实测：冷启动无弹窗；被挤掉时弹窗出现；F5 后弹窗消失并跳登录页；
  点「重新登录」进登录页不再弹；输账号密码后正常进入控制台。
- i18n 中英文案。

`web/` 下三个文件是 2026-11-20 从定制版设备/构建机取回的**原始文件**，不是重写版。

### patch-otg-net-first.py

`src/otg/manager.rs`：新增 `ordered_functions()`，把网络功能（rndis/ecm/ncm）排在
所有 UAC/HID 之前，`setup()` 建链和 `bind()` 时 `recreate_config_links()` 重建链都按这个顺序。

原因：Windows 的 RNDIS 驱动要求 RNDIS 是复合设备的第一个功能（第一个 IAD）。上游按
UAC → HID×4 → RNDIS 建，Windows 把它挂到 **MI_04**，`usb80236.sys` 启动失败
（代码 10，setupapi 里 `Configure Driver Package 0x00000bc3`）。手动挪到最前 → **MI_00**，
被控机 DHCP 拿到 192.168.6.62、ping <1ms（2026-11-25 实测，6.15 + Windows 6.11）。

部署脚本里的 `okvm-rndis-first.sh`（ExecStartPost）保留，给跑旧 deb 的设备用；
新二进制里它发现 RNDIS 已在第一位会直接退出，是 no-op。

### patch-console-ux.py

三个整文件（`web-console/`，2026-10-31 定制版原件）：

- `useVideoScaling.ts`：最近一次分辨率写进 `sessionStorage`，刷新先用它铺 16:9 舞台
- `ConsoleView.vue`：容器 `bg-black` → 透明（黑底来自容器，不是画面）；`<Transition name="fade">`
  根本没有对应 CSS（空操作）→ 换成真正的 `kvm-fade`；视频按 JetKVM 做法 `opacity 0→1 / 700ms`
  淡入；连接中/出错/无信号三种面板改成界面底色 + 网格；删掉 `videoLoading` 时清空尺寸的 watch
- `styles/console.css`：恢复原版点阵背景（上游被覆盖成 `background-image: none`）、
  `.kvm-connect` 透明、补 `kvm-fade` 过渡

> 覆盖前对比过 v261101：这三个文件的差别只有上述改动，没有别的功能被回退。
> 上游这三个文件以后若大改，需要重新对比再覆盖。

### patch-fps-select.py

修「视频配置里帧率下拉框经常是空的」：

- `useVideoDeviceConfiguration.ts`：`chooseFps`/`chooseResolution` 在能力列表为空时
  直接返回（原来会把 fps 清成 `null`，就是面板刚打开时设备列表还没加载完的那一下），
  并加 `watch([availableResolutions, availableFps])` 在列表到达后重新校验
- `VideoInputFields.vue`：下拉选项里补上「当前帧率」，设备没上报也能显示真实值

### patch-capture-fps.py

**采集层实时帧率（2026-12-02）**。原来的「实际帧率」三种模式口径不同：
WebRTC 取浏览器 `getStats().framesPerSecond`（1 秒平滑 + 1~2 秒延迟），
MJPEG 取客户端发送统计，直连 H.264 取客户端解码统计，都不是采集卡真实帧率。
旧定制版靠 `ONE_KVM_SKIP_STATIC` 跳过重复帧让数字"变实时"，但要在采集线程扫帧，
4K 下 RK3588 会卡，稀疏采样还会漏掉小光标变化。

改法：

- `src/video/pipeline/shared.rs` / `dmabuf.rs`：在 V4L2 出队处计数，
  `SharedVideoPipelineStats` 增加 `capture_fps`。Linux 下 USB UVC、CSI、MIPI
  都走同一个 `capture/linux.rs`，所以这个入口天生覆盖所有采集卡，与编码器/SoC 无关
- `src/video/streamer.rs` / `stream_manager.rs`：`StreamerStats` 增加 `capture_fps`，
  `/api/stream/status` 一并返回（MJPEG 模式下采集即输出）
- 前端 `ConsoleView.vue`：每秒轮询一次 `/api/stream/status`，
  「实际帧率」显示 `capture_fps`，非 MJPEG 模式额外显示「编码帧率」；
  设备信息事件更新时保留这两个值

不做静态跳过的原因：H.264 对静止画面本来就输出很短的 P 帧，跳过省下的带宽/CPU
有限；是否需要要按静态画面下的 `encoded_bytes/s` 和 CPU 实测决定。

### patch-otg-ncm-osdesc.py / patch-otg-ecm-iad.py / patch-otg-net-early-up.py

这三个都是 `src/otg/` 的网卡侧修复（Windows 兼容 + 链路速度）：

**NCM 认不出来**（`network.rs`）：上游只有 RNDIS 写 MS OS 描述符，NCM（上游默认模式）
什么都没写 → Windows 显示未知设备。补上 CompatibleID **`WINNCM`**（Windows in-box 的
UsbNcm.sys 认这个），ECM 没有 Windows 驱动，故意不写。

**ECM 的 IAD**（`network.rs`）：`bDeviceClass/SubClass/Protocol = 0xEF/0x02/0x01` 原来只对
RNDIS 写。复合设备（HID + 网卡）必须声明 IAD，现在三种模式都写。

**速度 0 bps**（`service.rs`）：Windows 在枚举后几十毫秒查一次链路速度，而 one-kvm 是
`bind(UDC)` → 解析网卡名 → nmcli 建桥（秒级），查询时网卡还没 carrier → 一直显示 0 bps。
改法是在 bind 之后、桥接之前先 `ip link set <if> up`（毫秒级）。
> 已经试过、**行不通**的方案：把桥接整体移到 bind 之前 —— 网卡名是 bind 之后内核才分配的，
> 那时 `ifname` 还是 `okvm-ecm%d` 这种模板，解析会失败（OTG 直接起不来）。

### patch-console-error-ux.py

**「连接失败」遮罩去掉全屏黑蒙版**（`ConsoleView.vue`）。

上游在视频断开 / `/dev/video0` 打不开时，在视频区叠一层 `bg-black/85` 的全屏黑蒙版，
跟我们的加载面板（透明底 + 点阵背景 + 蓝色转圈 + slate 文字）完全是两套风格 ——
切换时观感割裂，没画面时那块大黑框特别扎眼。

改成与加载面板一致：去掉 `bg-black/85` / `text-white`，背景透明让点阵透出来，
文字用 slate 系（亮/暗色都配），错误详情框从 `bg-slate-800/60` 改成浅色玻璃态。

> 前端是 rust-embed 编进二进制的，**打完补丁必须 `cd web && npm run build`**
> 再编译，否则界面上看不到变化。

### patch-hid-eshutdown-recovery.py —— ⚠ 已弃用（2026-11-26）

> **默认不要打这个补丁。** 两个原因:
> 1. 用户实际从没遇到过它要修的故障（键鼠假死、必须重启服务才能恢复）；
> 2. 它**不解决**"睡眠后拔插唤不醒" —— 那个状态下 HID 写入是**成功**的、不报
>    `eshutdown`，看门狗连触发条件都不满足，永远不会动。当时把它当成唤醒问题的
>    解法是错的。
>
> 留着只在一种情况下有副作用:端点错误码持续异常时悄悄重建 gadget，USB 会闪一下
> （正在挂虚拟光驱会断）。所以**脚本保留备查，但不加入构建流程**。
>
> 构建机上如果已经打过，出包前先回退。注意 `src/otg/service.rs` 同时被
> `patch-otg-net-early-up.py` 改过，`git checkout` 会连它一起退掉，必须把所有补丁重跑：
>
> ```bash
> cd /root/One-KVM
> git checkout -- src/otg/service.rs src/runtime/usb.rs src/runtime/supervisor.rs
> for p in patch-frame-rate patch-relogin patch-otg-net-first patch-console-ux \
>          patch-fps-select patch-console-error-ux patch-otg-ncm-osdesc \
>          patch-otg-ecm-iad patch-otg-net-early-up patch-usb-pid-per-mode; do
>   python3 tools/one-kvm-custom/$p.py .
> done
> ```
>
> 以下为原始说明，仅作背景保留。

**HID ESHUTDOWN 自愈**（`otg/service.rs` / `runtime/usb.rs` / `runtime/supervisor.rs`）。

拔插 USB / 被控机重启 / gadget 重建之后，`/dev/hidg*` 的端点会被内核 shutdown，
写键鼠返回 `ESHUTDOWN(108)`。原来的恢复只做「关句柄 + reopen 同一路径」，但问题在
端点状态、不在文件句柄，于是死循环：

```
INFO  Reopened HID device: /dev/hidg2
WARN  Failed to write mouse report: ... eshutdown (108)
INFO  Reopened HID device: /dev/hidg2          ← 无限重复
```

表现：键鼠假死；以及**「有时候唤不醒」**——S1 被控机靠按键报告直达来唤醒，
报告发不出去就唤不醒。现场只能人工 `systemctl restart one-kvm`。

补丁三段：
1. `OtgService::force_reconcile()` —— 标脏 `gadget_active` 后强制重建。
   **必须走这个**：`apply_config()` → `reconcile_gadget()` 在配置没变时会短路
   （`"OTG gadget already matches desired state"` 直接 return Ok），第一版就是这样
   写成"假重建"的。
2. `UsbCoordinator::force_otg_rebuild()` —— prepare → force_reconcile → reload HID。
3. `runtime/supervisor.rs` 看门狗 —— 每 2 秒看一次 HID 状态：
   - `eshutdown` 持续 **5 秒** → 重建（MSD 插拔的瞬时 eshutdown 不会误触）
   - `enoent`/`enodev` 持续 **15 秒** → 重建（节点消失；给用户改配置时的正常重建留余量）
   - 退避 10 → 20 → 40 → … → 120 秒封顶，恢复后归零

实测（6.70，`custom11251608`）：手动解绑 UDC 制造故障后，**16 秒自动恢复**，
UDC 重新绑定、`/dev/hidg0-3` 全部回来、按键恢复正常。

> ⚠ 和 one-kvm 自带的**硬件看门狗**（`src/watchdog/`，喂 `/dev/watchdog0`）不冲突，
> 两者互不调用：硬件看门狗管"进程卡死→整机重启"，这个只管"USB 端点坏了→重建 gadget"。
> 而且硬件看门狗开着也救不了这个问题——进程活得好好的，狗一直在喂。

### patch-web-defaults.py

**把默认 Web 配置改成 80 / 443 并且默认开启 HTTPS**（2026-11-27，产品决定）。

上游默认是 `8080 / 8443 / https_enabled=false`，客户拿到机器得自己改端口、自己开 HTTPS，
跳转补丁也只有在 HTTPS 打开后才生效——等于开箱即用不了。

改动 `WebConfig::default()`：

```rust
http_port: 80,        // 原 8080
https_port: 443,      // 原 8443
https_enabled: true,  // 原 false
```

前端 `SettingsView.vue` 的首屏占位值同步改（加载完会被接口覆盖，但首屏不能闪 8080）。

配合 `patch-http-redirect.py` 的效果：**新装机器 443 起 HTTPS，80 自动 308 跳转**。

> ⚠ 只影响**新配置**（`#[serde(default)]`）：存量设备的 DB 里已经存了 8080/8443/false，
> 不会被改。老机器要么在界面里改，要么直接改 DB。
> ⚠ 80/443 是特权端口；one-kvm 由 systemd 以 root 运行，可以绑。若 80 被别的服务占了，
> 跳转监听会记警告并跳过，443 主服务不受影响。

### patch-http-redirect.py

**HTTP 端口在开了 HTTPS 后完全不可用的问题**（2026-11-27）。

上游 `src/main.rs` 是单监听器设计：

```rust
let bind_port = if config.web.https_enabled { config.web.https_port } else { config.web.http_port };
```

`https_enabled=true` 时 **http_port 根本不监听**，所以客户输 `http://IP` 直接打不开
（不是拒绝连接，是没进程）。而这个产品形态下客户几乎一定是输 http 或者扫码。

改法：新增配置 `web.http_redirect`（默认 `true`）。当
`https_enabled && http_redirect && http_port != https_port` 时，在 http_port 上再起一个
**只做跳转**的小服务（不挂业务路由），返回 308 到 `https://host[:https_port]/path`；
端口不是 443 时 Location 会带上端口。绑定失败只记日志，不影响主服务。

界面：设置 → 网络 → 端口配置，HTTPS 开关下面多一个「启用 HTTP→HTTPS 跳转」，
两个端口仍然是可填的输入框。

```bash
python3 tools/one-kvm-custom/patch-http-redirect.py /root/One-KVM
cd web && npm run build      # 前端必须重编
bash /root/build-manual.sh   # 后端
```

> ⚠ 自签名证书跳到 https 后浏览器仍会警告，这是证书信任问题，跳转解决不了。

### patch-usb-pid-per-mode.py

**idProduct 按网卡模式错开**（`function.rs` / `network.rs` / `manager.rs`）。

即使 `WINNCM` 描述符写对了，NCM 仍然可能认不出来 —— 2026-11-25 在 6.70 + Win10 19045 上
查到根因：**Windows 按 VID+PID+bcdDevice 在 `HKLM\SYSTEM\CurrentControlSet\Control\usbflags`
缓存枚举结果，包括"这台设备有没有 MS OS 描述符"**。三种模式共用 `0x1d6b:0x0104`，只要有一次
枚举没拿到描述符（切换模式时 bind 失败 / 先跑过 RNDIS），Windows 就记住"没有"，之后
**再也不发 `0x03EE` / `0xCD` 请求**，NCM 永远拿不到 `WINNCM`，设备管理器里是问题代码 28。

怎么确认的（可复用）：在设备上挂 kprobe 抓所有 USB 控制请求
```bash
T=/sys/kernel/tracing
echo 'p:osusb composite_setup rt=+0($arg2):u8 rq=+1($arg2):u8 wv=+2($arg2):u16' > $T/kprobe_events
echo 1 > $T/events/kprobes/osusb/enable   # 然后重绑 UDC 触发枚举
grep osusb $T/trace | sed -E 's/.*osusb: //' | sort | uniq -c | sort -rn
# wv=1006(0x03EE)=要 OS 字符串描述符；rq=205(0xCD)=要 MS OS 描述符
```
实测：PID `0x0104` → 27 个 setup 请求，**0 个 0x03EE / 0 个 0xCD**；
换 `0x0105` → 立刻出现 **1 个 0x03EE + 7 个 0xCD**，Windows 装上 UsbNcm.sys，
`okvm-ncm0` 载波拉起来。

修法：不联网/RNDIS 用配置值（默认 `0x0104`）、NCM +1、ECM +2。

> **规矩**：以后只要改了 USB 描述符内容（加功能 / 改 class / 换 OS 描述符），
> 必须同时把 `bcdDevice` 加一。bcdDevice 也在缓存键里，不动它，装过老固件的机器
> 永远看不到新描述符。
>
> 现场应急（不重刷）：`reg delete "HKLM\SYSTEM\CurrentControlSet\Control\usbflags\1D6B01040100" /f`
> 然后拔插一次 USB。

## 直连 H.264 弱网优化（2026-12-03，6.68 实机）

补丁链：`patch-direct-av.py`（后端同会话音视频）→ `patch-direct-av-web.py`（前端）→
`patch-direct-loss.py` → `patch-direct-loss-tune.py` → `patch-direct-abr.py` →
`patch-direct-abr2.py` → `patch-direct-recovery.py` → `patch-direct-jitter.py` →
`patch-direct-netfix.py` → `patch-direct-netfix2.py` → `patch-direct-keyframe-async.py`
（`patch-direct-debug.py` 是诊断点）。

已完成：

- 音频 Opus 并入同一个 WebTransport 会话；视频/音频共用进程时钟与 PTS
- 客户端 WebCodecs 解码 + 动态抖动缓冲（基础 60ms，弱网自动升到 150ms）
- 视频分片 NACK 重传（4 次、重传双份）；关键帧走 QUIC 可靠流，
  丢包时同时走 datagram 双份，异步 task 发送避免阻塞 P 帧
- 音频 datagram 三份去重；ABR 以 NACK 频率/超时为信号，300kbps~4000kbps 自适应
- `window.__h264DirectDebug()` 可查目标码率、NACK 数、丢帧数、当前抖动缓冲

实测（浏览器端解码/绘制计数）：

| 场景 | 结果 |
|---|---|
| 无丢包 | 目标 4000kbps，16 秒解码 980 帧 / 绘制 980 帧，缓冲 **0ms**（直接绘制），最大帧间隔 40ms |
| 10% UDP 丢包（15s，214 包/422KB 被丢） | ~50-58fps，NACK 1 次，无丢帧 |
| 20% UDP 丢包（15s，405 包/892KB 被丢） | ~60fps，NACK 12~16 次，0 丢帧，自适应缓冲升到 ~90ms |

关键改动（`patch-direct-pacing.py` / `patch-direct-pacing2.py` / `patch-direct-fec.py`）：

- **发送端 pacing**：视频 datagram 进队列，按 ABR 码率 2ms 一档匀速发送（1.25 倍余量），
  NACK 重传插队；关键帧只走可靠流，避免大 IDR 突发挤死 P 帧
- **XOR FEC**：P 帧每 4 个分片加 1 个校验片，客户端本地恢复单丢片；
  ≤3 片的短帧改为双份发送
- 新会话开始把编码码率恢复到预设上限（ABR 下调不会残留到下一次会话）

结论：在本项目的静态/低动态 KVM 场景下，直连在 20% UDP 丢包内已能保持流畅，
与 WebRTC 的弱网表现基本相当；高动态画面（大 P 帧）下 FEC 的恢复上限仍是
每组 1 片，20% 以上丢包需继续验证。

## 验证结果（2026-11-25，6.15 实机）

`one-kvm_0.2.9+custom11250633_arm64.deb`（commit `d6532326`）：

| 项 | 结果 |
|---|---|
| 帧率（1080p60 源，单客户端） | 均值 **56.7 fps**，最低 55.3（未修的 0.2.9 是 ~28，恰好减半） |
| one-kvm CPU | 9.3% 均值（新的 DMA 复用路径） |
| 键盘 CapsLock 回环 | OK |
| 鼠标 | 绝对定位正常 |
| RNDIS | Windows 侧「以太网4 Remote NDIS」**IPv4 = Internet，425.9 Mbps**，重启后 2 分 23 秒即重新枚举 |
| 重新登录弹框 | 浏览器登录后用 curl 再登一次（单会话挤掉），5 秒内弹出「会话已被接管」遮罩框，`tools/verify-relogin.py` 可复现 |

> 备注：新二进制里 `ONE_KVM_SKIP_STATIC` / `ONE_KVM_SKIP_ROWS` 已经不存在（部署脚本和 deb 里的
> drop-in 仍会设置，属于无害无效变量）。静态画面不再跳帧，实测 CPU 也只有 9.3%，不需要它了。

## 直连 H.264 绿屏修复（2026-12-03，RK3588 实测）

`100.64.0.126`（AIoT-3588A）稳定复现：WebTransport 直连绿屏，WebSocket 正常。

根因：

1. 关键帧走 QUIC 可靠流，200KB 左右，通常晚于若干 datagram P 帧到达；
   客户端原来 `key && pts <= lastDecodedPts && !needKeyframe` 会把迟到关键帧丢掉。
2. datagram 不保证整帧到达，实测 10 秒数次 35~51ms 的 PTS 缺口（整帧丢失）；
   客户端只 NACK 分片，不检测整帧缺口，H.264 参考链断裂。
3. 丢帧后绿屏，后续关键帧又因迟到被丢 → 一直绿。

修复补丁链（按顺序）：

`patch-direct-green.py`（接受迟到关键帧 + PTS 缺口检测）→
`patch-direct-green-tune.py`（关键帧后 3 帧内不判缺口，避免关键帧风暴）→
`patch-direct-green-noreset.py`（去掉 `decoder.reset()`，部分硬件解码器 reset 后不出帧）→
`patch-direct-green-seq.py`（改用帧序号判断整帧丢失；断链后重建解码器实例）→
`patch-direct-green-buffer.py`（缓冲 P 帧，关键帧到达后按 seq 补齐）→
`patch-direct-green-replay.py`（补解期间跳过 `decodeQueueSize` 限流，避免启动卡 1~2 秒）。

尤其是最后两版：软件解码器能自行恢复，**必须用 headed Edge（GPU）验证**。
硬件解码器丢失一个 P 帧后会一直输出绿色 NV12，直接喂 IDR 也不恢复，
必须关闭旧实例、重建新解码器。连接初期 P 帧先于关键帧到达时，
还要把 P 帧缓冲下来，等关键帧到了再按序补解，否则首帧仍然绿。

实测（headed Edge + GPU，100.64.0.126，`0.2.9+custom12031222`）：
三轮 10 秒均 0 绿帧，首帧约 0.8~1.15 秒出现，最大帧间隔 45~172ms；
不再出现“先出画面再卡 1~2 秒”；WebSocket 正常。

## 直连 H.264 音频（2026-12-03）

卡顿原因有两层：

1. 页面进直连时先连了 `/api/ws/audio`；WT 音频到达后只阻止“以后”重连，
   没有断开已连上的 WS，两路 Opus 同时调度（12 秒起了 1137 个 BufferSource，约 95/秒）。
2. 即使断开 WS，WT datagram 音频丢包后没有 PLC/重传，仍有 14 次/12 秒的异常间隔。

实测（12 秒 BufferSource 调度）：

| 路径 | 源数量 | 异常间隔 |
|---|---|---|
| WT 音频 | 558 | 14 次（-9ms~121ms） |
| WS 音频 | 560 | 0 次，全部 20.0ms |
| WT 视频 + WS 音频 | 563 | 2 次（启动 41ms、偶发 49ms） |

处理（`patch-direct-audio-dual.py` → `patch-direct-audio-ws.py`）：

- WT 音频激活时立刻断开 WS，避免双路
- 默认忽略 WT 音频包，走 `/api/ws/audio`；
  需要对比时 `localStorage.h264WtAudio=1`

版本：`0.2.9+custom12031207`。

## 码率预设实时生效（2026-12-03）

首页「码率」三个按钮（速度优先/均衡/质量优先）之前基本是残废状态：

- 前端 `selectedBitratePreset` 固定为 Balanced，不读已保存配置
- 后端改预设会停管线 + 重连所有会话
- Direct H.264 的 WT 会话只在建立时读一次 max bitrate

修复（`patch-bitrate-preset-live.py`）：

- 后端直接对运行中的共享管线下发 SetBitrate，不重启/断流
- WT 会话每秒轮询配置码率，变化时下发 `maxbitrate` 控制
- 前端从 configStore 同步；按钮显示 1/4/8 Mbps；失败弹 toast

实测（6.62，YUYV 1080p60，`0.2.9+custom12031324`）：

| 模式 | 速度优先 | 均衡 | 质量优先 | 帧率 |
|---|---|---|---|---|
| WebRTC | ~1.0 Mbps | ~3.5 Mbps | ~3.1 Mbps | 60fps，无重连 |
| Direct H.264 | ~1.0 Mbps | ~3.2 Mbps | ~2.2 Mbps | 59.7fps，无重连 |

预设只改码率上限和 GOP；编码器仍是 VBR + Quality_Low，
静态画面下 Quality 实际码率可能低于 Balanced，属于内容相关行为。

## 教训

- 源码不是"临时/测试/备份文件"。清理磁盘时 `src/`、`patches/` 这类东西必须进保护名单。
- 定制改动一律落成项目目录里的补丁脚本（本目录），并在构建机上保留
  `git bundle` / tar 备份 + 至少要有一个远端。
