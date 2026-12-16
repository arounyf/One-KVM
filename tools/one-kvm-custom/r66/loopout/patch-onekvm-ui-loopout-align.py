#!/usr/bin/env python3
"""前端：「HDMI 环出」开关改用 settings-field 网格，开关放到第二列，
与下拉框/参数行的左边缘对齐（原来贴在整行最右边）。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "settings-field border-t"

SRC = "web/src/views/SettingsView.vue"
path = os.path.join(ROOT, SRC)
s = open(path, encoding="utf-8").read()
if MARKER in s:
    print("[SKIP] already aligned")
    sys.exit(0)

old = """                <div
                  class="flex items-center justify-between gap-4 border-t border-border/60 pt-4"
                >
                  <div class="space-y-0.5">
                    <Label for="video-loop-out">{{ t('settingsUi.loopOut') }}</Label>
                  </div>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>"""
new = """                <div class="settings-field border-t border-border/60 pt-4">
                  <Label for="video-loop-out">{{ t('settingsUi.loopOut') }}</Label>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>"""
n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL]: 匹配 {n} 次")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK]", SRC)
