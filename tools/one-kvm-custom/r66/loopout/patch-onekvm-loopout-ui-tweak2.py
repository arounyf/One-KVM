#!/usr/bin/env python3
"""去掉环出说明文字，采集参数行去掉浅色块，只保留与输入框同宽的三列。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/components/VideoInputFields.vue", [
    (
        '<dl class="grid grid-cols-3 gap-4 rounded-md border border-border/60 bg-muted/30 px-4 py-3 text-left"',
        '<dl class="grid grid-cols-3 gap-4"',
    ),
])

patch("web/src/views/SettingsView.vue", [
    (
        '''                    <Label for="video-loop-out">{{ t('settingsUi.loopOut') }}</Label>
                    <p class="text-xs text-muted-foreground">
                      {{ t('settingsUi.loopOutHelp') }}
                    </p>
                  </div>''',
        '''                    <Label for="video-loop-out">{{ t('settingsUi.loopOut') }}</Label>
                  </div>''',
    ),
])

print("done")
