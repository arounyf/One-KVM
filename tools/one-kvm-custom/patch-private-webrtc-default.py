"""私有/overlay 网络默认用 WebRTC（host-only），直连 H.264 仅手动选择。

WebRTC 在私有地址下本来就返回空 ICE 服务器（host 候选 only），
不经过 STUN/TURN；默认走它可避免直连的绿屏/JS 音频卡顿。
"""
import os, sys
ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
ROOT=ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

def patch(rel, pairs, marker):
    path=os.path.join(ROOT,rel); s=open(path,encoding="utf-8").read()
    if marker in s: print(f"[SKIP] {rel}"); return
    for old,new in pairs:
        n=s.count(old)
        if n!=1: sys.exit(f"[FAIL] {rel}: {n} -> {old[:70]!r}")
        s=s.replace(old,new,1)
    open(path,"w",encoding="utf-8",newline="\n").write(s); print(f"[OK] {rel}")

patch("web/src/views/ConsoleView.vue", [
    (
        """    (directTransport.value === 'h264' ||
      (directTransport.value === 'auto' && isPrivateOrOverlayHost())),""",
        """    // 私有/overlay 默认走 WebRTC host-only；直连必须手动选择
    directTransport.value === 'h264',""",
    ),
], marker="默认走 WebRTC host-only")

patch("web/src/components/VideoConfigPopover.vue", [
    (
        """  if (transport === 'h264') return 'direct'
  if (transport === 'auto' && isPrivateOrOverlayHost() && webCodecsAvailable) return 'direct'""",
        """  if (transport === 'h264') return 'direct'
  // auto：私有/overlay 也用 WebRTC（host-only），不经过 STUN/TURN""",
    ),
], marker="auto：私有/overlay 也用 WebRTC")

print("默认 WebRTC host-only 补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
