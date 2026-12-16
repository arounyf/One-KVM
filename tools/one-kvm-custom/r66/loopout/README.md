# R66 零拷贝环出（验证工具）

`r66loop2.c`：把 HDMI IN（rk628 → `/dev/video0`）的 NV12 画面，零拷贝送到 HDMI OUT
（VOP → HDMI TX）。**2026-12-11 在 R66 上实测通过**：1080p60、420 帧/7 秒、颜色正确，
用 RK3588 的 HDMI IN 接 R66 的 HDMI OUT 回采验证。

## 硬件前提（原理图确认）

- HDMI IN 只进 RK628（MIPI CSI → SoC）；RK628 的 HDMI TX 引脚 **NC**。
- HDMI OUT 只由 RK3566 的 HDMI TX 驱动。
- **没有硬件直通**，环出只能是"采集 → 内存 → VOP → HDMI TX"。

## 实现要点（踩坑记录）

1. **主平面不支持 NV12**
   R66 VOP 的 primary（Smart0）格式表里没有 NV12；必须用 **Esmart overlay**（本机 plane 99）。
   选面逻辑：CRTC 兼容 + 格式含 NV12，优先 primary，没有就 overlay。

2. **不能用 V4L2 MMAP 导出的 dmabuf 直接上屏**
   从 `VIDIOC_EXPBUF` 拿到的 dmabuf 用 `AddFB2(NV12)` 注册后（`imported=yes`），
   VOP 输出**纯绿**，与 buffer 内容无关。原厂 jetkvm 的 framebuffer 是 `imported=no`。
   **必须用 DRM 的 rockchip GEM 分配缓冲**，再导出 dmabuf 给 V4L2 采集。

3. **V4L2 DMABUF 的 plane 长度不是 sizeimage**
   rkcif 期望的 plane 长度是 **3133440**（1920×1632，带对齐），
   按 3110400（1920×1080×1.5）分配会 `QBUF: Invalid argument`。
   正确做法：`REQBUFS(DMABUF)` → `QUERYBUF` 取 `planes[0].length` → 按这个大小建 GEM。

4. **primary 平面要铺一层 XR24**
   原厂 jetkvm 也在 primary（Smart0）放 1920×1080 XR24 黑底，NV12 在 overlay 上叠加。

5. **模式选 1080p60**
   原厂选了 1080i；我们优先无隔行的 60Hz 模式。

## 链路

```
/dev/video0 (NV12)
   ↑ V4L2_MEMORY_DMABUF (fd)
DRM rockchip GEM (CONTIG, 3133440B) ── PRIME ──> dmabuf
   │ handle 直接 AddFB2(NV12)
   ▼
Esmart overlay (plane 99) ── atomic flip ──> video_port0 ──> HDMI TX
primary Smart0: XR24 黑底
```

## 编译运行（板上）

```bash
apt-get install -y gcc libdrm-dev
gcc -O2 -I/usr/include/libdrm -o r66loop2 r66loop2.c -ldrm
systemctl stop one-kvm        # /dev/video0 不能被 one-kvm 占用
./r66loop2 -t 30              # 运行 30 秒
```

## 已集成进 one-kvm（R66 + RK3588，2026-12-12 实测）

集成版走的是"**CPU 拷贝进 GEM 扫描缓冲**"（`loopout.c`），不是本工具的零拷贝：
one-kvm 的采集缓冲模型是 MMAP，要改成 DMABUF 入队才能零拷贝，留作后续优化。

- 后端：`src/video/loopout.rs`（FFI 绑定 `loopout_init/submit/close`），
  `CaptureStream::next_into` 在 `queue_buffer` 前把帧交给环出引擎；
- 配置：`video.loop_out_enabled`，默认关闭；`main.rs` 与保存接口同步到
  `loopout::set_enabled`；
- 常驻：没有远程观众时 **WebRTC 共享管道照样采集**，只是跳过编码
  （`shared.rs` 里 `loopout_only` 分支），`should_stop_pipeline` 在开启环出时返回 false；
- 开机自启：`RuntimeBuilder` 在启动重试任务前先 `set_enabled(true)`，再调
  `stream_manager.start()` → `ensure_video_pipeline_for_external()`；
- 前端：视频采集卡片里跟源设备时，下拉框在左、输入格式/分辨率/帧率在同一行右側，
  下方是「HDMI 环出」开关。

**RK3588 适配**：选面优先 primary（VOP2 只有 primary 真上屏），primary 不支持该格式
才退回 overlay（R66 的 NV12）；BGR24 在 DRM 侧声明 `DRM_FORMAT_RGB888`。
详见 [`适配分析/视美泰-3588A/HDMI环出实现.md`](../../../适配分析/视美泰-3588A/HDMI环出实现.md) 第八节。

**实测（R66，2026-12-12）**：开启环出后不开任何网页，
`/sys/kernel/debug/dri/0/state` 中 `plane[99]` 保持 `crtc=video_port0`、`fb=` 每 0.4s
在多个 framebuffer 间翻转；浏览器连上再断开后仍持续；WebRTC 同时出 1080p60 无回归。
CPU 约 43%（1080p60 采集 + 每帧拷贝，未做零拷贝优化）。

### 补丁脚本（幂等，按顺序打）

| 脚本 | 作用 |
|---|---|
| `patch-onekvm-loopout-toggle.py` | 配置项 + 保存逻辑 + 前端开关 |
| `patch-onekvm-loopout-engine.py` | `loopout.rs`、`build.rs` 编译 C 引擎、`CaptureStream` 挂接 |
| `patch-onekvm-loopout-persist.py` | 无观众不停流、开机/开启时启动 |
| `patch-onekvm-loopout-alwayson.py` | 无观众时共享管道照常采集、跳过编码 |
| `patch-onekvm-loopout-enabled-before-boot.py` | 修复开机重试任务早于 `set_enabled` 的时序 |
| `patch-onekvm-loopout-ui-*.py` | 前端排版（对齐、分隔线、去掉说明/浅色块） |
| `patch-onekvm-ui-params-spread.py` | 参数行按输入框宽度铺开：格式靠左、分辨率居中、帧率靠右（最终版） |
| `patch-onekvm-ui-loopout-align.py` | 「HDMI 环出」开关改用 settings-field 网格，与输入框左边缘对齐 |
| `patch-onekvm-ui-loopout-center.py` | 该行改 flex + 固定 180px 标签列，开关与标签上下居中 |
| ~~`patch-onekvm-ui-params-right.py`~~ | 已废弃：曾整组右对齐，用户要的是三段分布 |
| ~~`patch-onekvm-ui-inline-params.py`~~ | 已废弃：曾把参数移到下拉框同一行，用户要的是"只右移" |
| ~~`patch-onekvm-ui-merged-box.py`~~ | 已废弃：曾把下拉框与参数包进同一边框盒 |

> UI 四个脚本是逐次改出来的，从干净源码重放时按 merged-box → inline-params →
> params-right → params-spread 的顺序执行，最终生效的是 params-spread。

## 对 one-kvm 的后续改造方向

1. 采集改用 **DRM GEM 缓冲 + V4L2_MEMORY_DMABUF**（本工具已验证可行），取消每帧 memcpy；
2. RK3588 分支：格式映射（4K60 NV12 / 非 4K BGR24）和模式选择不同，平面选择逻辑相同；
   参考 `aiot-3588a/deploy/common/hdmi-loopout/loopplane3.c`。
