"""直连 ABR 二期：用 NACK 频率作为弱网信号。

上一轮 20% 丢包：NACK 把帧都补齐了（dropped/lossFrames 为 0），所以 ABR 没动作，
但重传放大会让帧到达变晚、显示掉到 ~32fps。现在：
- 客户端统计每秒 NACK 次数；>8 次/秒 -> 码率 ×0.7（重传减少、帧变小、恢复更快）
- 有超时丢帧 -> ×0.5
- 连续 2 秒无丢包且 NACK 很少 -> ×1.5 回升
- 服务端会话结束日志带上 NACK 次数，便于验证

用法：
    python3 tools/one-kvm-custom/patch-direct-abr2.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/composables/useH264Direct.ts", [
    (
        """  let lossFramesWindow = 0
  let lastLossFrames = 0""",
        """  let lossFramesWindow = 0
  let nackCountWindow = 0
  let nackTotal = 0
  let lastLossFrames = 0""",
    ),
    (
        """        if (missing.length) {
          entry.nacks += 1
          sendControl({ t: 'nack', seq, idx: missing })
        }""",
        """        if (missing.length) {
          entry.nacks += 1
          nackCountWindow += 1
          nackTotal += 1
          sendControl({ t: 'nack', seq, idx: missing })
        }""",
    ),
    (
        """        const lost = lossFramesWindow - lastLossFrames
        lastLossFrames = lossFramesWindow
        lastDroppedFrames = stats.value.dropped

        let next = targetBitrateKbps
        if (lost > 0) {
          next = Math.max(300, Math.round(targetBitrateKbps * 0.5))
          stableWindows = 0
        } else {
          stableWindows += 1
          if (stableWindows >= 2) {
            next = Math.min(maxBitrateKbps, Math.round(targetBitrateKbps * 1.5))
            stableWindows = 0
          }
        }""",
        """        const lost = lossFramesWindow - lastLossFrames
        const nacks = nackCountWindow
        lastLossFrames = lossFramesWindow
        lastDroppedFrames = stats.value.dropped
        nackCountWindow = 0

        let next = targetBitrateKbps
        if (lost > 0) {
          next = Math.max(300, Math.round(targetBitrateKbps * 0.5))
          stableWindows = 0
        } else if (nacks > 8) {
          // 重传放大：适度降码率，帧更小 -> 丢片更少、补齐更快
          next = Math.max(300, Math.round(targetBitrateKbps * 0.7))
          stableWindows = 0
        } else {
          stableWindows += 1
          if (stableWindows >= 2) {
            next = Math.min(maxBitrateKbps, Math.round(targetBitrateKbps * 1.5))
            stableWindows = 0
          }
        }""",
    ),
    (
        """    dropped,
    lossFramesWindow,""",
        """    dropped,
    lossFramesWindow,
    nackTotal,""",
    ),
    (
        """    lossFramesWindow = 0
    lastLossFrames = 0""",
        """    lossFramesWindow = 0
    nackCountWindow = 0
    nackTotal = 0
    lastLossFrames = 0""",
    ),
], marker="nackCountWindow")

patch("src/web/wt_video.rs", [
    (
        """    info!("webtransport: session {session_id} ended");""",
        """    info!("webtransport: session {session_id} ended (nacks={nack_count})");""",
    ),
], marker="(nacks={nack_count})")

print("ABR 二期（NACK 信号）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
