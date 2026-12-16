"""直连 H.264 绿屏修复（RK3588 / WebTransport）。

根因（2026-12-03 实测 100.64.0.126）：
1. 关键帧走 QUIC 可靠流，通常晚于若干 datagram P 帧到达；
   客户端原来的 `key && pts <= lastDecodedPts && !needKeyframe` 会把它丢掉。
2. QUIC datagram 不保证帧级可靠，整帧丢失后客户端只按 PTS 丢弃后续帧，
   但没有检测“帧缺口”，也不会主动要关键帧。
3. 结果：一次整帧丢失后参考链断裂，后续关键帧又因迟到被丢弃，
   画面一直绿屏，直到重建会话。

修复：
- 关键帧一律接受；迟到或 needKeyframe 时 reset 解码器，让 IDR 重建参考链。
- P 帧 PTS 相对上一帧跳变 > 28ms 视为丢帧：停止解码并请求关键帧。

用法：
    python3 tools/one-kvm-custom/patch-direct-green.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "lateKey" in s:
    print("[SKIP] useH264Direct.ts（已打过）")
    sys.exit(0)

old = """    if (!key && pts <= lastDecodedPts) return
    if (key && pts <= lastDecodedPts && !needKeyframe) return
"""
new = """    if (!key && pts <= lastDecodedPts) return
    // 关键帧必须接受：QUIC 可靠流通常晚于若干 datagram P 帧到达。
    // 迟到或解码链已断时重置解码器，让 IDR 重新建立参考链。
    const lateKey = key && decoder !== null && pts <= lastDecodedPts
    if (lateKey || (key && needKeyframe && decoder !== null)) {
      try {
        decoder!.reset()
      } catch {
        /* ignore */
      }
    }
    // P 帧 PTS 跳变超过约 1.5 帧（28ms）视为整帧丢失：
    // 不继续喂坏参考链，直接要关键帧。
    if (!key && lastDecodedPts > 0 && pts > lastDecodedPts + 28000) {
      needKeyframe = true
      requestKeyframe()
      return
    }
"""

if s.count(old) != 1:
    sys.exit(f"[FAIL] 匹配 {s.count(old)} 次")
s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] useH264Direct.ts 绿屏修复")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
