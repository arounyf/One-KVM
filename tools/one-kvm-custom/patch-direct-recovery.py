"""直连弱网阶段 2.2：关键帧走 QUIC 可靠流 + ABR 加快。

诊断（20% UDP 丢包）：
- ABR 确实把 4000 降到 300 kbps，但丢包开始后有 2~4 秒几乎不出帧
- 原因：IDR 也走 datagram，20% 丢包下几乎必然缺片，NACK 补不齐 ->
  反复请求新 IDR -> 又丢，形成风暴，直到码率低到 IDR 足够小

改法：
- 关键帧改走 WebTransport 单向可靠流（QUIC 自动重传），P 帧继续走 datagram
  帧格式：[3][seq u32][pts_us i64][len u32][Annex-B]
- 客户端读取 incomingUnidirectionalStreams，逐个流解析
- ABR：丢包时每秒 ×0.5（更快到低码率）；连续 2 秒无丢包后每秒 ×1.5 回升；
  不再用解码队列丢帧作为降码率依据（会卡在低码率）

用法：
    python3 tools/one-kvm-custom/patch-direct-recovery.py [仓库根目录]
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


# ---- 服务端：IDR 走可靠流 ----
patch("src/web/wt_video.rs", [
    (
        "const MSG_CONTROL: u8 = 2;",
        "const MSG_CONTROL: u8 = 2;\nconst MSG_KEYFRAME: u8 = 3;",
    ),
    (
        """                let duplicate_key = key
                    && lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false);
                if !send_video_fragments(&connection, seq, key, pts_us, data, duplicate_key) {
                    break;
                }
                retained.push_back((seq, pts_us, frame.clone()));""",
        """                if key {
                    // IDR 走 QUIC 可靠流：丢包由 QUIC 自动重传，避免 datagram 缺片
                    if let Ok(opening) = connection.open_uni().await {
                        if let Ok(mut stream) = opening.await {
                        let mut header = Vec::with_capacity(17);
                        header.push(MSG_KEYFRAME);
                        header.extend_from_slice(&seq.to_be_bytes());
                        header.extend_from_slice(&pts_us.to_be_bytes());
                        header.extend_from_slice(&(data.len() as u32).to_be_bytes());
                        if stream.write_all(&header).await.is_ok()
                            && stream.write_all(data).await.is_ok()
                        {
                            let _ = stream.finish().await;
                        }
                        }
                    }
                    continue;
                }
                let duplicate_key = false;
                if !send_video_fragments(&connection, seq, key, pts_us, data, duplicate_key) {
                    break;
                }
                retained.push_back((seq, pts_us, frame.clone()));""",
    ),
], marker="MSG_KEYFRAME")

# ---- 客户端：读取可靠关键帧流 ----
patch("web/src/composables/useH264Direct.ts", [
    (
        "const MSG_CONTROL = 2",
        "const MSG_CONTROL = 2\nconst MSG_KEYFRAME = 3\nconst KEYFRAME_HEADER = 17",
    ),
    (
        """  function sweepNack() {""",
        """  async function readKeyframeStream(stream: ReadableStream<Uint8Array>) {
    const reader = stream.getReader()
    const parts: Uint8Array[] = []
    let total = 0
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (value) {
          parts.push(value)
          total += value.byteLength
        }
      }
    } catch {
      return
    }
    if (total < KEYFRAME_HEADER) return
    const data = new Uint8Array(total)
    let offset = 0
    for (const part of parts) {
      data.set(part, offset)
      offset += part.byteLength
    }
    if (data[0] !== MSG_KEYFRAME) return
    const dv = new DataView(data.buffer, data.byteOffset, data.byteLength)
    const pts = Number(dv.getBigInt64(5))
    const length = dv.getUint32(13)
    if (length === 0 || KEYFRAME_HEADER + length > data.byteLength) return
    handleFrame(true, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))
  }

  async function readKeyframeStreams() {
    if (!wt) return
    const reader = wt.incomingUnidirectionalStreams.getReader()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (value) void readKeyframeStream(value)
      }
    } catch {
      /* closed */
    }
  }

  function sweepNack() {""",
    ),
    (
        """      startNackSweep()
      void readDatagrams()""",
        """      startNackSweep()
      void readDatagrams()
      void readKeyframeStreams()""",
    ),
    (
        """      // ABR：有丢帧/超时就降 20%，连续 3 秒稳定升 10%
      if (maxBitrateKbps > 0 && targetBitrateKbps > 0) {
        const newLoss = lossFramesWindow - lastLossFrames
        const newDrops = stats.value.dropped - lastDroppedFrames
        lastLossFrames = lossFramesWindow
        lastDroppedFrames = stats.value.dropped

        let next = targetBitrateKbps
        if (newLoss > 0 || newDrops > 0) {
          next = Math.max(300, Math.round(targetBitrateKbps * 0.8))
          stableWindows = 0
        } else {
          stableWindows += 1
          if (stableWindows >= 3) {
            next = Math.min(maxBitrateKbps, Math.round(targetBitrateKbps * 1.1))
            stableWindows = 0
          }
        }
        if (next !== targetBitrateKbps) {
          targetBitrateKbps = next
          sendControl({ t: 'bitrate', kbps: next })
        }
      }""",
        """      // ABR：丢包 -> 每秒减半；连续 2 秒无丢包 -> 每秒 ×1.5 回升
      if (maxBitrateKbps > 0 && targetBitrateKbps > 0) {
        const lost = lossFramesWindow - lastLossFrames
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
        }
        if (next !== targetBitrateKbps) {
          targetBitrateKbps = next
          sendControl({ t: 'bitrate', kbps: next })
        }
      }""",
    ),
], marker="MSG_KEYFRAME")

print("直连弱网阶段 2.2（可靠关键帧 + ABR 加快）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
