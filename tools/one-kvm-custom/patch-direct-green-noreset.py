"""绿屏修复：不要 reset() 解码器。

实测部分硬件解码器（Edge/RK3588 场景）在 reset() 后不再输出帧，
表现为关键帧每秒都在解，但 canvas 一直是绿色。
H.264 IDR 本身就能重置参考链，直接把关键帧喂给现有解码器即可。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "不要 reset()" in s:
    print("[SKIP] useH264Direct.ts（已去掉 reset）")
    sys.exit(0)

old = """    // 关键帧必须接受：QUIC 可靠流通常晚于若干 datagram P 帧到达。
    // 迟到或解码链已断时重置解码器，让 IDR 重新建立参考链。
    const lateKey = key && decoder !== null && pts <= lastDecodedPts
    if (lateKey || (key && needKeyframe && decoder !== null)) {
      try {
        decoder!.reset()
      } catch {
        /* ignore */
      }
    }
"""
new = """    // 关键帧必须接受：QUIC 可靠流通常晚于若干 datagram P 帧到达。
    // 不要 reset()：部分硬件解码器 reset 后会停止出帧。
    // H.264 IDR 本身就能重置参考链，直接喂给现有解码器即可。
"""
if s.count(old) != 1:
    sys.exit(f"[FAIL] reset 块匹配 {s.count(old)} 次")
s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 去掉 decoder.reset()")
