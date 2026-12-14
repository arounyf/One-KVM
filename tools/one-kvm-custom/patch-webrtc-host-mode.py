"""新增「WebRTC 直连（host-only）」模式。

- 新传输选项 `host`：不请求 STUN/TURN、禁用 mDNS host 候选、
  offer 带 host_only，服务端该会话不生成 TURN 候选
- 使用浏览器原生 WebRTC 媒体栈（抖动缓冲/NACK/FEC/音画同步）
- 内网/overlay 默认走 WebRTC（auto 不再默认直连 H.264）
- 原直连 H.264 保留为手动「直连」实验选项

用法：
    python3 tools/one-kvm-custom/patch-webrtc-host-mode.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/one-kvm"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- ConsoleView：transport 支持 host；直连仅手动 ----
patch("web/src/views/ConsoleView.vue", [
    (
        "import { useH264Direct, isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
        "import { useH264Direct, isWebCodecsAvailable } from '@/composables/useH264Direct'",
    ),
    (
        "const directTransport = ref<'auto' | 'h264' | 'webrtc'>(",
        "const directTransport = ref<'auto' | 'h264' | 'webrtc' | 'host'>(",
    ),
    (
        """  ((typeof localStorage !== 'undefined' ? localStorage.getItem('videoTransport') : null) as
    | 'auto'
    | 'h264'
    | 'webrtc'
    | null) || 'auto',""",
        """  ((typeof localStorage !== 'undefined' ? localStorage.getItem('videoTransport') : null) as
    | 'auto'
    | 'h264'
    | 'webrtc'
    | 'host'
    | null) || 'auto',""",
    ),
    (
        "async function handleTransportChange(value: 'auto' | 'h264' | 'webrtc') {",
        "async function handleTransportChange(value: 'auto' | 'h264' | 'webrtc' | 'host') {",
    ),
], marker="| 'host'")


# ---- VideoConfigPopover：第四种模式 ----
patch("web/src/components/VideoConfigPopover.vue", [
    (
        "import { isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
        "import { isWebCodecsAvailable } from '@/composables/useH264Direct'",
    ),
    (
        "  transport?: 'auto' | 'h264' | 'webrtc'",
        "  transport?: 'auto' | 'h264' | 'webrtc' | 'host'",
    ),
    (
        "  (e: 'update:transport', value: 'auto' | 'h264' | 'webrtc'): void",
        "  (e: 'update:transport', value: 'auto' | 'h264' | 'webrtc' | 'host'): void",
    ),
    (
        """const displayMode = computed<'mjpeg' | 'webrtc' | 'direct'>(() => {""",
        """const displayMode = computed<'mjpeg' | 'webrtc' | 'direct' | 'host'>(() => {""",
    ),
    (
        """  const transport = props.transport ?? 'auto'
  if (transport === 'h264') return 'direct'
  // auto：私有/overlay 也用 WebRTC（host-only），不经过 STUN/TURN""",
        """  const transport = props.transport ?? 'auto'
  if (transport === 'h264') return 'direct'
  if (transport === 'host') return 'host'
  // auto：私有/overlay 也用 WebRTC（host-only），不经过 STUN/TURN""",
    ),
    (
        """  if (mode === 'direct') {
    handleVideoModeChange('h264')
    emit('update:transport', 'h264')""",
        """  if (mode === 'host') {
    if (props.videoMode === 'mjpeg') handleVideoModeChange('h264')
    emit('update:transport', 'host')
    return
  }
  if (mode === 'direct') {
    handleVideoModeChange('h264')
    emit('update:transport', 'h264')""",
    ),
    (
        """                  {{ displayMode === 'mjpeg' ? 'MJPEG' : displayMode === 'direct' ? t('actionbar.modeDirect') : 'WebRTC' }}""",
        """                  {{ displayMode === 'mjpeg' ? 'MJPEG'
                    : displayMode === 'direct' ? t('actionbar.modeDirect')
                    : displayMode === 'host' ? t('actionbar.modeWebrtcDirect')
                    : 'WebRTC' }}""",
    ),
    (
        """                <SelectItem value="webrtc" class="text-xs">WebRTC</SelectItem>""",
        """                <SelectItem value="webrtc" class="text-xs">WebRTC</SelectItem>
                <SelectItem value="host" class="text-xs">{{ t('actionbar.modeWebrtcDirect') }}</SelectItem>""",
    ),
], marker="modeWebrtcDirect")


# ---- ActionBar 透传 host ----
patch("web/src/components/ActionBar.vue", [
    (
        "  transport?: 'auto' | 'h264' | 'webrtc'",
        "  transport?: 'auto' | 'h264' | 'webrtc' | 'host'",
    ),
    (
        "  (e: 'update:transport', mode: 'auto' | 'h264' | 'webrtc'): void",
        "  (e: 'update:transport', mode: 'auto' | 'h264' | 'webrtc' | 'host'): void",
    ),
], marker="| 'host'")

# ---- useWebRTC：host 模式强制 host-only ----
patch("web/src/composables/useWebRTC.ts", [
    (
        """function isPrivateOrOverlayHost(): boolean {""",
        """function isHostOnlyTransport(): boolean {
  try {
    return localStorage.getItem('videoTransport') === 'host'
  } catch {
    return false
  }
}

function isPrivateOrOverlayHost(): boolean {""",
    ),
    (
        """  if (isPrivateOrOverlayHost()) {
    allowMdnsHostCandidates = false""",
        """  if (isPrivateOrOverlayHost() || isHostOnlyTransport()) {
    allowMdnsHostCandidates = false""",
    ),
    (
        """      const hostOnly = isPrivateOrOverlayHost()""",
        """      const hostOnly = isPrivateOrOverlayHost() || isHostOnlyTransport()""",
    ),
], marker="isHostOnlyTransport")

# ---- i18n ----
patch("web/src/i18n/zh-CN.ts", [
    (
        "    modeDirect:",
        "    modeWebrtcDirect: 'WebRTC 直连（无 STUN/TURN）',\n    modeDirect:",
    ),
], marker="modeWebrtcDirect")
patch("web/src/i18n/en-US.ts", [
    (
        "    modeDirect:",
        "    modeWebrtcDirect: 'WebRTC Direct (no STUN/TURN)',\n    modeDirect:",
    ),
], marker="modeWebrtcDirect")

print("WebRTC host-only 模式补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
