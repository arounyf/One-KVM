"""绿屏修复 v3：按帧序号重排，关键帧到达后把缓冲的后续帧补齐。

问题：连接刚建立时，datagram P 帧先到，关键帧可靠流后到。
客户端在关键帧到达前把 P 帧丢了，关键帧到达后直接从“更晚的 P 帧”开始解，
参考链缺一段，硬件解码器就会出绿，直到下一个关键帧。

做法：
- 解码器未就绪或检测到 seq 缺口时，不丢帧，先缓冲（最多 300 帧）。
- 关键帧到达时，解码关键帧，再把缓冲里 seq 连续的后续帧按顺序补解。
- 缓冲里缺帧时继续请求关键帧，不再喂坏参考链。

用法：
    python3 tools/one-kvm-custom/patch-direct-green-buffer.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "pendingFrames" in s:
    print("[SKIP] useH264Direct.ts（已打过 v3）")
    sys.exit(0)

s = s.replace(
    "  let lastFrameSeq = -1\n",
    "  let lastFrameSeq = -1\n  let lastDecodedFrameSeq = -1\n"
    "  const pendingFrames: Array<{ seq: number; pts: number; data: Uint8Array }> = []\n",
    1,
)

# 在 handleFrame 之后插入排队/补齐逻辑
anchor = "  function handleWsBinary(buffer: ArrayBuffer) {"
insert = """  function bufferWtFrame(seq: number, pts: number, data: Uint8Array) {
    pendingFrames.push({ seq, pts, data })
    while (pendingFrames.length > 300) {
      pendingFrames.shift()
      needKeyframe = true
    }
    if (!needKeyframe) {
      needKeyframe = true
      requestKeyframe()
    }
  }

  function drainPendingFrames() {
    pendingFrames.sort((a, b) => a.seq - b.seq)
    while (pendingFrames.length) {
      const f = pendingFrames[0]!
      if (f.seq <= lastDecodedFrameSeq) {
        pendingFrames.shift()
        continue
      }
      if (f.seq !== lastDecodedFrameSeq + 1) break
      pendingFrames.shift()
      handleFrame(false, f.pts, f.data)
      lastDecodedFrameSeq = f.seq
    }
    if (pendingFrames.length && pendingFrames[0]!.seq !== lastDecodedFrameSeq + 1) {
      // 缓冲里仍有缺口：继续等关键帧，不能从这里接着解
      needKeyframe = true
      requestKeyframe()
    }
  }

  function queueWtFrame(seq: number, pts: number, data: Uint8Array) {
    if (lastDecodedFrameSeq < 0) {
      bufferWtFrame(seq, pts, data)
      return
    }
    if (seq <= lastDecodedFrameSeq) return
    if (seq !== lastDecodedFrameSeq + 1) {
      bufferWtFrame(seq, pts, data)
      return
    }
    handleFrame(false, pts, data)
    lastDecodedFrameSeq = seq
    drainPendingFrames()
  }

  function queueWtKeyframe(seq: number, pts: number, data: Uint8Array) {
    // 参考链正常时，迟到的旧关键帧直接忽略，避免把解码位置倒回去。
    // 断链时旧关键帧也修不了，只能等一个 seq 更新的关键帧。
    if (decoder && seq <= lastDecodedFrameSeq) return
    // 只保留关键帧之后的帧；关键帧之前的已被它覆盖
    for (let i = pendingFrames.length - 1; i >= 0; i--) {
      if (pendingFrames[i]!.seq <= seq) pendingFrames.splice(i, 1)
    }
    handleFrame(true, pts, data)
    lastDecodedFrameSeq = seq
    needKeyframe = false
    drainPendingFrames()
  }

"""
if s.count(anchor) != 1:
    sys.exit(f"[FAIL] anchor 匹配 {s.count(anchor)} 次")
s = s.replace(anchor, insert + anchor, 1)

# 关键帧流改为排队入口
s = s.replace(
    """    if (seq > lastFrameSeq) lastFrameSeq = seq
    handleFrame(true, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))""",
    """    if (seq > lastFrameSeq) lastFrameSeq = seq
    queueWtKeyframe(seq, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))""",
    1,
)

# datagram 帧完成改为排队入口
s = s.replace(
    """          const missed = lastFrameSeq >= 0 && seq > lastFrameSeq + 1
          if (seq > lastFrameSeq) lastFrameSeq = seq
          if (missed) {
            needKeyframe = true
            requestKeyframe()
          }
          if (!needKeyframe) handleFrame(entry.key, entry.pts, data)""",
    """          if (seq > lastFrameSeq) lastFrameSeq = seq
          queueWtFrame(seq, entry.pts, data)""",
    1,
)

for marker in ("pendingFrames", "queueWtFrame", "queueWtKeyframe"):
    if marker not in s:
        sys.exit(f"[FAIL] 缺少 {marker}")

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 帧缓冲重排完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
