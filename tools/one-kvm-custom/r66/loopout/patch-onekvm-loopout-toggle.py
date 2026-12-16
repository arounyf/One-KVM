#!/usr/bin/env python3
"""给 one-kvm 增加「HDMI 环出」配置项和设置页开关（视频采集卡片内）。

用法: patch-onekvm-loopout-toggle.py [one-kvm 根目录]
默认 /root/Repositories/opensource/One-KVM
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# 1. Rust schema: VideoConfig
patch("src/config/schema/web.rs", [
    (
        "    pub fps: u32,\n    pub quality: u32,\n}",
        "    pub fps: u32,\n    pub quality: u32,\n    /// HDMI 环出：把 HDMI IN 画面同时输出到本地 HDMI OUT\n    pub loop_out_enabled: bool,\n}",
    ),
    (
        "            fps: 30,\n            quality: 80,\n        }",
        "            fps: 30,\n            quality: 80,\n            loop_out_enabled: false,\n        }",
    ),
], marker="pub loop_out_enabled: bool")

# 2. Rust update struct
patch("src/web/handlers/config/types.rs", [
    (
        "    pub quality: Option<u32>,\n}",
        "    pub quality: Option<u32>,\n    pub loop_out_enabled: Option<bool>,\n}",
    ),
    (
        "        if let Some(quality) = self.quality {\n            config.quality = quality;\n        }\n    }",
        "        if let Some(quality) = self.quality {\n            config.quality = quality;\n        }\n        if let Some(loop_out_enabled) = self.loop_out_enabled {\n            config.loop_out_enabled = loop_out_enabled;\n        }\n    }",
    ),
], marker="pub loop_out_enabled: Option<bool>")

# 3. TS types
patch("web/src/types/generated.ts", [
    (
        "export interface VideoConfig {\n\tdevice?: string;\n\tformat?: string;\n\twidth: number;\n\theight: number;\n\tfps: number;\n\tquality: number;\n}",
        "export interface VideoConfig {\n\tdevice?: string;\n\tformat?: string;\n\twidth: number;\n\theight: number;\n\tfps: number;\n\tquality: number;\n\tloop_out_enabled?: boolean;\n}",
    ),
    (
        "export interface VideoConfigUpdate {\n\tdevice?: string;\n\tformat?: string;\n\twidth?: number;\n\theight?: number;\n\tfps?: number;\n\tquality?: number;\n}",
        "export interface VideoConfigUpdate {\n\tdevice?: string;\n\tformat?: string;\n\twidth?: number;\n\theight?: number;\n\tfps?: number;\n\tquality?: number;\n\tloop_out_enabled?: boolean;\n}",
    ),
], marker="loop_out_enabled?: boolean")

# 4. SettingsView: state / load / save / switch
patch("web/src/views/SettingsView.vue", [
    ("  video_fps: 30,\n", "  video_fps: 30,\n  video_loop_out: false,\n"),
    ("      video_fps: video.fps || 30,\n", "      video_fps: video.fps || 30,\n      video_loop_out: video.loop_out_enabled ?? false,\n"),
    (
        "          ? { device: config.value.video_device || undefined }",
        "          ? {\n              device: config.value.video_device || undefined,\n              loop_out_enabled: config.value.video_loop_out,\n            }",
    ),
    (
        "              fps: toConfigFps(config.value.video_fps),\n            },",
        "              fps: toConfigFps(config.value.video_fps),\n              loop_out_enabled: config.value.video_loop_out,\n            },",
    ),
    (
        "                  @refresh=\"refreshInputStatus\"\n                />\n              </CardContent>",
        "                  @refresh=\"refreshInputStatus\"\n                />\n                <div class=\"flex items-center justify-between gap-4\">\n                  <div class=\"space-y-0.5\">\n                    <Label for=\"video-loop-out\">{{ t('settingsUi.loopOut') }}</Label>\n                    <p class=\"text-xs text-muted-foreground\">\n                      {{ t('settingsUi.loopOutHelp') }}\n                    </p>\n                  </div>\n                  <Switch id=\"video-loop-out\" v-model=\"config.video_loop_out\" />\n                </div>\n              </CardContent>",
    ),
], marker="video_loop_out")

# 5. i18n（中英）
patch("web/src/i18n/settings-ui.ts", [
    (
        "  saveCapture: '保存采集设置',",
        "  saveCapture: '保存采集设置',\n  loopOut: 'HDMI 环出',\n  loopOutHelp:\n    '把 HDMI IN 的画面直接输出到 HDMI OUT（本地显示），与远程 KVM 同时工作。',",
    ),
    (
        "  saveCapture: 'Save capture',",
        "  saveCapture: 'Save capture',\n  loopOut: 'HDMI loop-out',\n  loopOutHelp:\n    'Show the HDMI IN picture on the local HDMI OUT while remote KVM keeps working.',",
    ),
], marker="loopOut:")

print("done")
