"""绿屏修复 v2：用帧序号检测整帧丢失，断链后重建解码器。

硬件解码器（Edge + GPU）实测：丢失一个 datagram P 帧后，后续 P 帧全部输出
绿色 NV12；直接喂 IDR 也不会恢复。软件解码器则能自行恢复。

改为：
- 跟踪编码器帧序号；发现 seq 跳号（整帧丢失）立即停止解码并请求关键帧。
- 关键帧到达且 needKeyframe 时，关闭旧解码器、重建一个新的再解 IDR。
- 去掉 PTS 缺口判断（关键帧迟到会导致误报和关键帧风暴）。

用法：
    python3 tools/one-kvm-custom/patch-direct-green-seq.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "lastFrameSeq" in s:
    print("[SKIP] useH264Direct.ts（已打过 v2）")
    sys.exit(0)

# 1) 新增 lastFrameSeq
s = s.replace(
    "  let lastDecodedSeq = -1\n  let framesAfterKey = 0",
    "  let lastDecodedSeq = -1\n  let lastFrameSeq = -1",
    1,
)

# 2) 去掉 PTS 缺口判断和 framesAfterKey
s = s.replace(
    """    if (key) framesAfterKey = 0
    // 关键帧后先让 3 个 P 帧过去：迟到关键帧会把 lastDecodedPts 拉回去，
    // 立刻判缺口会反复请求关键帧。
    if (!key && framesAfterKey >= 3 && lastDecodedPts > 0 && pts > lastDecodedPts + 28000) {
      needKeyframe = true
      requestKeyframe()
      return
    }
""",
    "",
    1,
)
s = s.replace("      if (!key) framesAfterKey += 1\n", "", 1)

# 3) needKeyframe 时重建解码器，而不是复用旧的硬件实例
s = s.replace(
    """    } else if (needKeyframe) {
      if (!key) {
        waitKeyframeDrops += 1
        return
      }
      ensureDecoder(data)
      needKeyframe = false
    }""",
    """    } else if (needKeyframe) {
      if (!key) {
        waitKeyframeDrops += 1
        return
      }
      // 硬件解码器断链后可能一直出绿帧，必须换一个新实例
      try {
        decoder?.close()
      } catch {
        /* ignore */
      }
      decoder = null
      decoderCodec = ''
      ensureDecoder(data)
      needKeyframe = false
    }""",
    1,
)

# 4) 关键帧流：记录 seq，保证后续 P 帧序号连续
s = s.replace(
    """    const dv = new DataView(data.buffer, data.byteOffset, data.byteLength)
    const pts = Number(dv.getBigInt64(5))
    const length = dv.getUint32(13)
    if (length === 0 || KEYFRAME_HEADER + length > data.byteLength) return
    handleFrame(true, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))""",
    """    const dv = new DataView(data.buffer, data.byteOffset, data.byteLength)
    const seq = dv.getUint32(1)
    const pts = Number(dv.getBigInt64(5))
    const length = dv.getUint32(13)
    if (length === 0 || KEYFRAME_HEADER + length > data.byteLength) return
    if (seq > lastFrameSeq) lastFrameSeq = seq
    handleFrame(true, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))""",
    1,
)

# 5) datagram 帧完成：seq 跳号视为整帧丢失，先要关键帧，不喂坏参考链
s = s.replace(
    """          wtReassembly.delete(seq)
          lastDecodedSeq = seq
          handleFrame(entry.key, entry.pts, data)""",
    """          wtReassembly.delete(seq)
          lastDecodedSeq = seq
          const missed = lastFrameSeq >= 0 && seq > lastFrameSeq + 1
          if (seq > lastFrameSeq) lastFrameSeq = seq
          if (missed) {
            needKeyframe = true
            requestKeyframe()
          }
          if (!needKeyframe) handleFrame(entry.key, entry.pts, data)""",
    1,
)

for marker in ("lastFrameSeq", "const missed", "换一个新实例"):
    if marker not in s:
        sys.exit(f"[FAIL] 缺少 {marker}")

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 序号断帧检测 + 解码器重建")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
