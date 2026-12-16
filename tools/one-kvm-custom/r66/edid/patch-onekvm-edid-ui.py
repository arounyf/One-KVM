#!/usr/bin/env python3
"""one-kvm 前端：视频采集卡片里加 EDID 选择（默认 / 自定义 hex）。

参考 JetKVM 的 video 设置：预设 + 自定义 EDID，保存后由后端写到 RK628。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker=None):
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


# ---- 类型 ----
patch("web/src/types/generated.ts", [
    ("""export interface VideoConfig {
\tdevice?: string;
\tformat?: string;
\twidth: number;
\theight: number;
\tfps: number;
\tquality: number;
\tloop_out_enabled?: boolean;
}""",
     """export interface VideoConfig {
\tdevice?: string;
\tformat?: string;
\twidth: number;
\theight: number;
\tfps: number;
\tquality: number;
\tloop_out_enabled?: boolean;
\tedid?: string;
}"""),
    ("""\tquality?: number;
\tloop_out_enabled?: boolean;
}

export interface VncConfigResponse {""",
     """\tquality?: number;
\tloop_out_enabled?: boolean;
\tedid?: string;
}

export interface VncConfigResponse {"""),
], marker="\tedid?: string;")

# ---- i18n ----
patch("web/src/i18n/settings-ui.ts", [
    ("""    '把 HDMI IN 的画面直接输出到 HDMI OUT（本地显示），与远程 KVM 同时工作。',
  saveEncoder:""",
     """    '把 HDMI IN 的画面直接输出到 HDMI OUT（本地显示），与远程 KVM 同时工作。',
  edid: 'EDID',
  edidDefault: '默认（DELL D2721H 1080p60）',
  edidCustom: '自定义 EDID（hex）',
  edidPlaceholder: '粘贴 256 字节 EDID 的 512 位 hex；留空表示使用默认',
  saveEncoder:"""),
    ("""    'Show the HDMI IN picture on the local HDMI OUT while remote KVM keeps working.',
  saveEncoder:""",
     """    'Show the HDMI IN picture on the local HDMI OUT while remote KVM keeps working.',
  edid: 'EDID',
  edidDefault: 'Default (DELL D2721H 1080p60)',
  edidCustom: 'Custom EDID (hex)',
  edidPlaceholder: 'Paste 512 hex chars (256-byte EDID); leave empty for default',
  saveEncoder:"""),
], marker="edidDefault:")

# ---- SettingsView ----
patch("web/src/views/SettingsView.vue", [
    # 模式状态 + 切换处理
    ("""const config = ref({
  video_device: '',""",
     """const videoEdidMode = ref<'default' | 'custom'>('default')
function onEdidModeChange(value: unknown) {
  const mode = String(value) === 'custom' ? 'custom' : 'default'
  videoEdidMode.value = mode
  if (mode === 'default') config.value.video_edid = ''
}

const config = ref({
  video_device: '',"""),
    # 默认值
    ("""  video_loop_out: false,
  hid_backend: 'ch9329',""",
     """  video_loop_out: false,
  video_edid: '',
  hid_backend: 'ch9329',"""),
    # 保存：source-following 分支
    ("""              device: config.value.video_device || undefined,
              loop_out_enabled: config.value.video_loop_out,""",
     """              device: config.value.video_device || undefined,
              edid: videoEdidMode.value === 'default' ? '' : config.value.video_edid,
              loop_out_enabled: config.value.video_loop_out,"""),
    # 保存：可配置分支
    ("""              fps: toConfigFps(config.value.video_fps),
              loop_out_enabled: config.value.video_loop_out,""",
     """              fps: toConfigFps(config.value.video_fps),
              edid: videoEdidMode.value === 'default' ? '' : config.value.video_edid,
              loop_out_enabled: config.value.video_loop_out,"""),
    # 加载
    ("""    config.value = {
      video_device: video.device || '',""",
     """    videoEdidMode.value = video.edid ? 'custom' : 'default'
    config.value = {
      video_device: video.device || '',
      video_edid: video.edid || '',"""),
    # UI：环出开关下面加 EDID 行
    ("""                <div class="flex items-center gap-6 border-t border-border/60 pt-4">
                  <Label for="video-loop-out" class="w-[180px] shrink-0">{{ t('settingsUi.loopOut') }}</Label>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>
""",
     """                <div class="flex items-center gap-6 border-t border-border/60 pt-4">
                  <Label for="video-loop-out" class="w-[180px] shrink-0">{{ t('settingsUi.loopOut') }}</Label>
                  <Switch id="video-loop-out" v-model="config.video_loop_out" />
                </div>
                <div class="flex items-start gap-6 border-t border-border/60 pt-4">
                  <Label for="video-edid" class="w-[180px] shrink-0 pt-2">{{ t('settingsUi.edid') }}</Label>
                  <div class="min-w-0 flex-1 space-y-2">
                    <Select :model-value="videoEdidMode" @update:model-value="onEdidModeChange">
                      <SelectTrigger id="video-edid" class="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="default">{{ t('settingsUi.edidDefault') }}</SelectItem>
                        <SelectItem value="custom">{{ t('settingsUi.edidCustom') }}</SelectItem>
                      </SelectContent>
                    </Select>
                    <textarea
                      v-if="videoEdidMode === 'custom'"
                      v-model="config.video_edid"
                      rows="4"
                      spellcheck="false"
                      class="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs"
                      :placeholder="t('settingsUi.edidPlaceholder')"
                    />
                  </div>
                </div>
"""),
], marker="videoEdidMode")

print("done")
