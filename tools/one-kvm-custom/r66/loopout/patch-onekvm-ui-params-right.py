#!/usr/bin/env python3
"""前端：三个参数仍留在下拉框下方那一行，只把整组往右移，
右边缘对齐下拉框右边缘（不套框、不并排）。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "flex justify-end"

SRC = "web/src/views/SettingsView.vue"
path = os.path.join(ROOT, SRC)
s = open(path, encoding="utf-8").read()
if MARKER in s:
    print("[SKIP] already right-aligned")
    sys.exit(0)

pairs = [
    # 1) 去掉并排的 flex 行和下拉框容器，恢复下拉框直接挂在字段里
    (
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
        """                  <Select
""",
    ),
    # 2) 下拉框后收掉字段，参数块移到字段外、整组靠右
    (
        """                  </Select>
                    </div>
                  <div
                    v-if="selectedDevice?.control_mode === 'source_following'"
                    class="min-w-0 flex-1"
                  >
""",
        """                  </Select>
                </div>
                <div
                  v-if="selectedDevice?.control_mode === 'source_following'"
                  class="flex justify-end"
                >
""",
    ),
    # 3) 去掉多出来的两层收尾 div
    (
        """                  </div>
                  </div>
                </div>
                <VideoInputFields
                  v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
""",
        """                  </div>
                <VideoInputFields
                  v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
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
