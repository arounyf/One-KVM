"""区分原生 WebRTC 与 host-only：显式选 WebRTC 时仍按配置使用 STUN/TURN。

- 显式 `videoTransport=webrtc`：原生语义，私有地址也请求 ICE 服务器（可用 TURN）
- `host`：强制 host-only，不请求 STUN/TURN
- `auto` + 私有/overlay：host-only（安全默认）；auto + 公网：原生 WebRTC
"""
import os, sys
ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
ROOT=ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

def patch(rel, pairs, marker):
    path=os.path.join(ROOT,rel); s=open(path,encoding="utf-8").read()
    if marker in s: print(f"[SKIP] {rel}"); return
    for old,new in pairs:
        n=s.count(old)
        if n!=1: sys.exit(f"[FAIL] {rel}: {n} -> {old[:80]!r}")
        s=s.replace(old,new,1)
    open(path,"w",encoding="utf-8",newline="\n").write(s); print(f"[OK] {rel}")

patch("web/src/composables/useWebRTC.ts", [
    (
        """function isHostOnlyTransport(): boolean {
  try {
    return localStorage.getItem('videoTransport') === 'host'
  } catch {
    return false
  }
}""",
        """function isHostOnlyTransport(): boolean {
  try {
    return localStorage.getItem('videoTransport') === 'host'
  } catch {
    return false
  }
}

function isNativeWebRtcTransport(): boolean {
  try {
    return localStorage.getItem('videoTransport') === 'webrtc'
  } catch {
    return false
  }
}""",
    ),
    (
        """  if (isPrivateOrOverlayHost() || isHostOnlyTransport()) {
    allowMdnsHostCandidates = false""",
        """  const hostOnly = isHostOnlyTransport()
    || (isPrivateOrOverlayHost() && !isNativeWebRtcTransport())
  if (hostOnly) {
    allowMdnsHostCandidates = false""",
    ),
    (
        """      const hostOnly = isPrivateOrOverlayHost() || isHostOnlyTransport()""",
        """      const hostOnly = isHostOnlyTransport()
        || (isPrivateOrOverlayHost() && !isNativeWebRtcTransport())""",
    ),
], marker="isNativeWebRtcTransport")

patch("web/src/components/VideoConfigPopover.vue", [
    (
        "import { isWebCodecsAvailable } from '@/composables/useH264Direct'",
        "import { isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
    ),
    (
        """  if (transport === 'host') return 'host'
  // auto：私有/overlay 也用 WebRTC（host-only），不经过 STUN/TURN""",
        """  if (transport === 'host') return 'host'
  if (transport === 'auto' && isPrivateOrOverlayHost()) return 'host'
  // auto + 公网：原生 WebRTC""",
    ),
], marker="auto + 公网")

print("原生 WebRTC / host-only 语义区分完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
