#!/usr/bin/env python3
"""前端：「HDMI 环出」行的开关上下居中。

settings-field 是 grid + align-items:start，标签还有 7px 顶内边距，
开关因此在顶部偏高。改成 flex items-center：标签固定 180px（与网格
第一列同宽）、间距 24px（同网格 gap），开关自然垂直居中且左边缘不变。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = 'for="video-loop-out" class="w-[180px]'

SRC = "web/src/views/SettingsView.vue"
path = os.path.join(ROOT, SRC)
s = open(path, encoding="utf-8").read()
if MARKER in s:
    print("[SKIP] already centered")
    sys.exit(0)

old = """                <div class="settings-field border-t border-border/60 pt-4">
                  <Label for="video-loop-out">{{ t('settingsUi.loopOut') }}</Label>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>"""
new = """                <div class="flex items-center gap-6 border-t border-border/60 pt-4">
                  <Label for="video-loop-out" class="w-[180px] shrink-0">{{ t('settingsUi.loopOut') }}</Label>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>"""
n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL]: 匹配 {n} 次")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK]", SRC)
