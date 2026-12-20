# R66 EDID 运行时切换（参考 JetKVM）

## 原理（JetKVM）

- 配置存 `EdidString`，前端是"预设 + 自定义 hex"；
- `setEDID`：HPD 拉低 2 秒（`hostDisplayChangeHPDLow`）→ 写新 EDID → HPD 拉起，
  被控机会把它当成"拔掉又插上的另一台显示器"，重新读 EDID、重选分辨率。

## R66 实现

| 层 | 位置 |
|---|---|
| 内核 | `tools/base-build/rk3566/kernel/patches/0009-rk628-edid-runtime.patch`：`/sys/bus/i2c/devices/1-0050/rk628_edid`，读 256 字节 hex，写 512 位 hex 或 `default`；workqueue 里 plugout → 写 EDID → HPD 低 2 秒 → hotplug 重新锁相 |
| one-kvm 后端 | `patch-onekvm-edid.py`：`video.edid` 配置、校验、保存时写 sysfs、开机 3 秒后重放 |
| one-kvm 前端 | `patch-onekvm-edid-ui.py`：视频采集卡片「EDID」行（默认 / 自定义 hex） |

## 使用

设置 → 视频 → 视频采集 → EDID：

- **默认（DELL D2721H 1080p60）**：清空配置，驱动 probe 时写内置 EDID；
- **自定义 EDID（hex）**：粘贴 256 字节 EDID 的 512 位 hex（每 128 字节校验和必须为 0），
  随「保存采集设置」生效；切换时 HDMI 会断开约 2 秒。

## 实测（2026-12-14）

UI 保存自定义 EDID → `dmesg`：`edid: applied custom EDID, HPD low for 2s` →
2 秒后重新锁定 `1920x1080@60` → WebRTC 出画面；切回默认同样正常。

## 预设分辨率清单（2026-12-19 完善）

`gen-presets.py` 生成 One-KVM 1080p / 2K / 4K30 / 4K60 四个预设（256 字节、双块校验和）：

- 基础 Established：640×480@60、800×600@60、1024×768@60；
- 8 个 Standard Timing：1280×800、1280×960、1280×1024、1440×900、1600×900、
  1600×1200、1680×1050、1920×1200（60Hz）；
- CTA VDB：1280×720@50/60、1920×1080@24/25/30/50/60、720×480p、720×576p、640×480p；
- `one-kvm-4k`：首选 DTD 由 4K60/594MHz 改为 **3840×2160@30/297MHz**（与 Max TMDS
  340MHz 自洽），另含 2560×1440 DTD、4K24/25/30（CTA VIC 93/94/95 与 HDMI VIC 1/2/3），
  去掉 4K50（VIC 96）、4K60（VIC 97 / Y420VDB）和末尾无效 DTD；2K 预设保持首选
  2560×1440@59.95/241.5MHz、Max TMDS 245MHz。
- `one-kvm-4k60`（仅 `rkhdmirx` / RK3588 可见）：首选 3840×2160@60/594MHz，
  HDMI VSDB 与 HDMI Forum VSDB Max TMDS 均为 600MHz（SCDC + RR），CTA VDB 含
  4K24~4K60，不含 YCbCr 4:2:0；R66 的 RK628 前端不展示该预设。

更新 TS 后执行 `npm run build` 重编前端并重新打 one-kvm deb。
