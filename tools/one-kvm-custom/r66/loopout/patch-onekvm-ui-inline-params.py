#!/usr/bin/env python3
"""前端：撤销"同一边框盒"合并，只改相对位置——三个参数放到下拉框右侧同一行。

 视频设备  [rkcif (video0) ▾]    输入格式 NV12   分辨率 1920x1080   帧率 60 FPS

跟源设备（source_following）才并排；可配置设备保持下拉框占满整列。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "w-72 shrink-0"

SRC = "web/src/views/SettingsView.vue"
path = os.path.join(ROOT, SRC)
s = open(path, encoding="utf-8").read()
if MARKER in s:
    print("[SKIP] already inline")
    sys.exit(0)

pairs = [
    # 1) 下拉框恢复自带边框（不再嵌进共享盒子）
    (
        """                    <SelectTrigger
                      id="video-device"
                      class="w-full"
                      :class="
                        selectedDevice?.control_mode === 'source_following'
                          ? 'rounded-none border-0'
                          : undefined
                      "
                      ><SelectValue :placeholder="t('settings.selectDevice')"
                    /></SelectTrigger>
""",
        """                    <SelectTrigger id="video-device" class="w-full"
                      ><SelectValue :placeholder="t('settings.selectDevice')"
                    /></SelectTrigger>
""",
    ),
    # 2) 去掉共享外框，改一行 flex：下拉框 + 参数
    (
        """                  <div
                    :class="
                      selectedDevice?.control_mode === 'source_following'
                        ? 'overflow-hidden rounded-md border border-input bg-background'
                        : undefined
                    "
                  >
                  <Select
""",
        """                  <div class="flex items-center gap-6">
                    <div
                      :class="
                        selectedDevice?.control_mode === 'source_following'
                          ? 'w-72 shrink-0'
                          : 'flex-1'
                      "
                    >
                  <Select
""",
    ),
    # 3) 关闭下拉框容器；参数块改成同一行的剩余宽度
    (
        """                  </Select>
                  <div
                    v-if="selectedDevice?.control_mode === 'source_following'"
                    class="border-t border-input px-3 py-2.5"
                  >
""",
        """                  </Select>
                    </div>
                  <div
                    v-if="selectedDevice?.control_mode === 'source_following'"
                    class="min-w-0 flex-1"
                  >
""",
    ),
]
for old, new in pairs:
    n = s.count(old)
    if n != 1:
        sys.exit(f"[FAIL]: 匹配 {n} 次 -> {old[:80]!r}")
    s = s.replace(old, new, 1)

open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK]", SRC)
