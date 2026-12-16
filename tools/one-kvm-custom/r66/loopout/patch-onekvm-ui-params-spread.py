#!/usr/bin/env python3
"""前端：参数行按输入框宽度铺开——输入格式靠左（对齐输入框起点）、
分辨率居中（相对输入框）、帧率靠右（对齐输入框右边缘）。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "spread"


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


patch("web/src/views/SettingsView.vue", [
    # 1) 下拉框外面套一层，参数行和它同宽
    (
        """                  <Label for="video-device">{{ t('settings.videoDevice') }}</Label>
                  <Select
""",
        """                  <Label for="video-device">{{ t('settings.videoDevice') }}</Label>
                  <div class="space-y-2">
                  <Select
""",
    ),
    # 2) 参数行挪进同一个容器，占满输入框宽度
    (
        """                  </Select>
                </div>
                <div
                  v-if="selectedDevice?.control_mode === 'source_following'"
                  class="flex justify-end"
                >
""",
        """                  </Select>
                  <div
                    v-if="selectedDevice?.control_mode === 'source_following'"
                    class="w-full"
                  >
""",
    ),
    # 3) 补齐收尾的 div
    (
        """                    />
                  </div>
                <VideoInputFields
                  v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
""",
        """                    />
                  </div>
                  </div>
                </div>
                <VideoInputFields
                  v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
""",
    ),
    # 4) 参数组件用铺开对齐
    (
        """                    <VideoInputFields
                      :device="selectedDevice"
""",
        """                    <VideoInputFields
                      spread
                      :device="selectedDevice"
""",
    ),
], marker=None)

# VideoInputFields 增加 spread 道具
patch("web/src/components/VideoInputFields.vue", [
    (
        """  resolutionFpsInline?: boolean
  refreshing?: boolean
}>""",
        """  resolutionFpsInline?: boolean
  spread?: boolean
  refreshing?: boolean
}>""",
    ),
    (
        """      <dl class="grid grid-cols-3 gap-4" :class="compact ? 'text-xs' : 'text-sm'">
        <div class="min-w-0 space-y-1">
          <dt class="text-muted-foreground">{{ t('videoInput.format') }}</dt>""",
        """      <dl
        class="grid grid-cols-3 gap-4"
        :class="[compact ? 'text-xs' : 'text-sm', spread ? 'w-full' : '']"
      >
        <div class="min-w-0 space-y-1" :class="spread ? 'text-left' : undefined">
          <dt class="text-muted-foreground">{{ t('videoInput.format') }}</dt>""",
    ),
    (
        """        <div class="min-w-0 space-y-1">
          <dt class="text-muted-foreground">{{ t('videoInput.resolution') }}</dt>""",
        """        <div class="min-w-0 space-y-1" :class="spread ? 'text-center' : undefined">
          <dt class="text-muted-foreground">{{ t('videoInput.resolution') }}</dt>""",
    ),
    (
        """        <div class="min-w-0 space-y-1">
          <dt class="text-muted-foreground">{{ t('videoInput.frameRate') }}</dt>""",
        """        <div class="min-w-0 space-y-1" :class="spread ? 'text-right' : undefined">
          <dt class="text-muted-foreground">{{ t('videoInput.frameRate') }}</dt>""",
    ),
], marker=None)

print("done")
