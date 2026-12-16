"""修复：已通过可靠流解码的关键帧，其 datagram 冗余副本不应再触发 NACK/丢帧。

现象：无丢包时 NACK 仍持续增长、ABR 掉到 300kbps。
原因：关键帧双通道（可靠流 + datagram）中，datagram 副本分片可能不全；
客户端已经从可靠流解出该关键帧，却还对这个旧 PTS 的 datagram 重组项
发 NACK、超时计 dropped，形成自伤反馈。

改法：sweepNack 里，若 entry.pts <= lastDecodedPts（该时间点已解码），
直接删除重组项，不发 NACK、不计数。

用法：
    python3 tools/one-kvm-custom/patch-direct-netfix2.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

path = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(path, encoding="utf-8").read()

marker = "entry.pts <= lastDecodedPts"
if marker in s:
    print("[SKIP] useH264Direct.ts（已打过）")
    sys.exit(0)

old = """  function sweepNack() {
    const now = performance.now()
    for (const [seq, entry] of wtReassembly) {
      if (entry.received === entry.total) continue
      const age = now - entry.firstSeen"""
new = """  function sweepNack() {
    const now = performance.now()
    for (const [seq, entry] of wtReassembly) {
      if (entry.received === entry.total) continue
      // 该帧已经通过可靠流/其他路径解码：冗余 datagram 副本直接丢弃
      if (entry.pts <= lastDecodedPts) {
        wtReassembly.delete(seq)
        continue
      }
      const age = now - entry.firstSeen"""

if s.count(old) != 1:
    sys.exit(f"[FAIL] sweepNack 锚点 {s.count(old)} 次")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] useH264Direct.ts 忽略已解码关键帧的冗余分片")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
