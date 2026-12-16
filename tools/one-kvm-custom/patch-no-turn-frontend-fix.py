"""修正:私有/VPN 地址要在调用接口之前就判定为 host-only。

原逻辑只有接口异常/返回空时才看 host,而接口只要配了 STUN 就返回非空,
导致私有网段仍然拿到 STUN 候选。
"""
import pathlib
import sys

p = pathlib.Path.home() / "one-kvm/web/src/composables/useWebRTC.ts"
t = p.read_text()

if "isPrivateOrOverlayHost" in t:
    print("SKIP (already patched)")
    sys.exit(0)

HEAD_OLD = "async function fetchIceServers(): Promise<RTCIceServer[]> {\n  try {"
HEAD_NEW = """function isPrivateOrOverlayHost(): boolean {
  const host = typeof window !== 'undefined' ? window.location.hostname : ''
  return (
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host === '::1' ||
    host === '[::1]' ||
    /^192\\.168\\./.test(host) ||
    /^10\\./.test(host) ||
    /^172\\.(1[6-9]|2\\d|3[01])\\./.test(host) ||
    /^100\\.(6[4-9]|[7-9]\\d|1[01]\\d|12[0-7])\\./.test(host) ||
    /^169\\.254\\./.test(host) ||
    host.endsWith('.local') ||
    host.includes(':')
  )
}

async function fetchIceServers(): Promise<RTCIceServer[]> {
  // 定制版:私有/VPN 地址直接用 host 候选,不请求 STUN/TURN,
  // 避免用户网络已经打通还走中继。
  if (isPrivateOrOverlayHost()) {
    allowMdnsHostCandidates = false
    console.log('[WebRTC] private/overlay host -> host candidates only')
    return []
  }

  try {"""

if HEAD_OLD not in t:
    print("FAIL: head pattern not found")
    sys.exit(1)
t = t.replace(HEAD_OLD, HEAD_NEW, 1)

DUP = """
  const host = typeof window !== 'undefined' ? window.location.hostname : ''
  const isLocalConnection =
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host === '::1' ||
    host === '[::1]' ||
    /^192\\.168\\./.test(host) ||
    /^10\\./.test(host) ||
    /^172\\.(1[6-9]|2\\d|3[01])\\./.test(host) ||
    /^100\\.(6[4-9]|[7-9]\\d|1[01]\\d|12[0-7])\\./.test(host) ||
    /^169\\.254\\./.test(host) ||
    host.endsWith('.local') ||
    host.includes(':')

  if (isLocalConnection) {
    allowMdnsHostCandidates = false
    console.log('[WebRTC] Local connection detected, using host candidates only')
    return []
  }
"""
if DUP in t:
    t = t.replace(DUP, "", 1)
    print("OK   duplicate private-host block removed")
else:
    print("WARN duplicate block not found (check manually)")

p.write_text(t)
print("done")
