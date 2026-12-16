#!/usr/bin/env python3
"""前端：把「视频设备」下拉框与输入格式/分辨率/帧率并进同一个边框控件。

source_following（RK628 这类跟源设备）时：
  ┌──────────────────────────┐
  │ rkcif (video0)         ▾ │
  ├──────────────────────────┤
  │ 输入格式 分辨率 帧率      │
  └──────────────────────────┘
其它（可配置）设备维持原样。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "source_following' ? 'overflow-hidden rounded-md border border-input bg-background'"


def patch(rel, pairs):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if MARKER in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


SRC = "web/src/views/SettingsView.vue"

patch(SRC, [
    # 1) 打开统一边框
    (
        """                  <Select
                    :model-value="config.video_device"
""",
        """                  <div
                    :class="
                      selectedDevice?.control_mode === 'source_following'
                        ? 'overflow-hidden rounded-md border border-input bg-background'
                        : undefined
                    "
                  >
                  <Select
                    :model-value="config.video_device"
""",
    ),
    # 2) 下拉框嵌进盒子时去掉自己的圆角和边框
    (
        """                    <SelectTrigger id="video-device" class="w-full"
                      ><SelectValue :placeholder="t('settings.selectDevice')"
                    /></SelectTrigger>
""",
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
    ),
    # 3) 三个参数并进盒子的第二行，随后的独立 VideoInputFields 只给非跟源设备
    (
        """                  </Select>
                </div>
                <VideoInputFields
                  v-if="selectedDevice"
""",
        """                  </Select>
                  <div
                    v-if="selectedDevice?.control_mode === 'source_following'"
                    class="border-t border-input px-3 py-2.5"
                  >
                    <VideoInputFields
                      :device="selectedDevice"
                      :formats="availableFormatOptions"
                      :resolutions="availableResolutions"
                      :fps-options="availableFps"
                      :format="config.video_format"
                      :resolution="videoResolutionSelection"
                      :fps="config.video_fps"
                      :refreshing="refreshingInputStatus"
                      @update:format="config.video_format = $event"
                      @update:resolution="videoResolutionSelection = $event"
                      @update:fps="config.video_fps = $event"
                      @refresh="refreshInputStatus"
                    />
                  </div>
                  </div>
                </div>
                <VideoInputFields
                  v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
""",
    ),
])

print("done")
