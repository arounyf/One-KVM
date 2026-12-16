"""调试开关：localStorage.forceRelay=1 时强制 ICE 只使用 relay 候选。

仅用于验证 TURN 中继链路，不影响正常用户。
"""
import os, sys
ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
ROOT=ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"
path=os.path.join(ROOT,"web/src/composables/useWebRTC.ts")
s=open(path,encoding="utf-8").read()
if "forceRelay" in s:
    print("[SKIP]"); sys.exit(0)
old="""function createPeerConnection(iceServers: RTCIceServer[]): RTCPeerConnection {
  const config: RTCConfiguration = { iceServers }"""
new="""function createPeerConnection(iceServers: RTCIceServer[]): RTCPeerConnection {
  const config: RTCConfiguration = { iceServers }
  try {
    if (localStorage.getItem('forceRelay') === '1') {
      config.iceTransportPolicy = 'relay'
      console.log('[WebRTC] forceRelay=1 -> iceTransportPolicy relay')
    }
  } catch {
    /* ignore */
  }"""
if s.count(old)!=1: sys.exit(f"[FAIL] {s.count(old)}")
s=s.replace(old,new,1)
open(path,"w",encoding="utf-8",newline="\n").write(s)
print("[OK] forceRelay hook")
