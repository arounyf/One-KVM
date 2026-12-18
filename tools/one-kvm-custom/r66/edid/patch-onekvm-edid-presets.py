#!/usr/bin/env python3
"""one-kvm 前端：EDID 预设列表（参考 JetKVM 的预设 + 自定义）。

预设由 `edidPresets.ts` 提供：One-KVM 2k60hz / 4k60hz（EDID 产品名 One-KVM）、
TF2421 1080p60hz（EDID 产品名 TF2421）；另有「One-KVM 1080p60hz（默认，驱动内置）」和「自定义 hex」。
保存时把选中的 hex 写进 video.edid，后端按既有流程应用。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker=None, allow_multi=False):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n == 0 or (n != 1 and not allow_multi):
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/views/SettingsView.vue", [
    # import
    ("import VideoInputFields from '@/components/VideoInputFields.vue'\n",
     "import VideoInputFields from '@/components/VideoInputFields.vue'\n"
     "import { edidPresets } from '@/lib/edidPresets'\n"),
    # 选择状态 + 处理
    ("""const videoEdidMode = ref<'default' | 'custom'>('default')
function onEdidModeChange(value: unknown) {
  const mode = String(value) === 'custom' ? 'custom' : 'default'
  videoEdidMode.value = mode
  if (mode === 'default') config.value.video_edid = ''
}
""",
     """const videoEdidChoice = ref<string>('default')
function onEdidChoiceChange(value: unknown) {
  const choice = String(value ?? '')
  videoEdidChoice.value = choice
  if (choice === 'default') {
    config.value.video_edid = ''
  } else if (choice !== 'custom') {
    config.value.video_edid = edidPresets.find((preset) => preset.id === choice)?.hex ?? ''
  }
}
"""),
    # 保存 payload（两处）
    ("              edid: videoEdidMode.value === 'default' ? '' : config.value.video_edid,\n",
     "              edid: config.value.video_edid,\n"),
    # 加载
    ("    videoEdidMode.value = video.edid ? 'custom' : 'default'\n",
     """    const savedEdid = (video.edid || '').toLowerCase()
    const savedPreset = edidPresets.find((preset) => preset.hex.toLowerCase() === savedEdid)
    videoEdidChoice.value = !savedEdid ? 'default' : savedPreset ? savedPreset.id : 'custom'
"""),
    # 下拉框 + 选项
    ("""                    <Select :model-value="videoEdidMode" @update:model-value="onEdidModeChange">
                      <SelectTrigger id="video-edid" class="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="default">{{ t('settingsUi.edidDefault') }}</SelectItem>
                        <SelectItem value="custom">{{ t('settingsUi.edidCustom') }}</SelectItem>
                      </SelectContent>
                    </Select>
""",
     """                    <Select :model-value="videoEdidChoice" @update:model-value="onEdidChoiceChange">
                      <SelectTrigger id="video-edid" class="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="default">{{ t('settingsUi.edidDefault') }}</SelectItem>
                        <SelectItem v-for="preset in edidPresets" :key="preset.id" :value="preset.id">
                          {{ preset.name }}
                        </SelectItem>
                        <SelectItem value="custom">{{ t('settingsUi.edidCustom') }}</SelectItem>
                      </SelectContent>
                    </Select>
"""),
    # 自定义 textarea 的显示条件
    ("""                      v-if="videoEdidMode === 'custom'"
""",
     """                      v-if="videoEdidChoice === 'custom'"
"""),
], marker="videoEdidChoice", allow_multi=True)

print("done")
