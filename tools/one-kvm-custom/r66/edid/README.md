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
