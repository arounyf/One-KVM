"""直连 H.264 阶段 2：丢包恢复。

服务端（wt_video.rs）：
- 保留最近 16 帧，处理客户端 NACK：按 seq 重发指定分片
- 音频 datagram 连发两次（客户端按 seq 去重），抵抗单包丢失
- 控制消息改为 JSON：{"t":"keyframe"} / {"t":"nack","seq":N,"idx":[...]}

客户端（useH264Direct.ts）：
- 分片重组表移到 composable 级，记录首包时间与 NACK 次数
- 每 30ms 扫描：缺失 >35ms 且未超重试次数 -> 发 NACK
- 缺失 >250ms 仍未凑齐 -> 丢弃该帧并请求关键帧（参考链已断）
- 音频按 seq 去重

用法：
    python3 tools/one-kvm-custom/patch-direct-loss.py [仓库根目录]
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


patch("src/web/wt_video.rs", [
    (
        "use std::collections::HashMap;",
        "use std::collections::{HashMap, VecDeque};",
    ),
    (
        "use serde::Serialize;",
        "use serde::{Deserialize, Serialize};",
    ),
    (
        "use crate::video::codec::registry::VideoEncoderType;",
        "use crate::video::codec::registry::VideoEncoderType;\n"
        "use crate::video::pipeline::EncodedVideoFrame;",
    ),
    (
        "const MSG_CONTROL: u8 = 2;",
        "const MSG_CONTROL: u8 = 2;\nconst MAX_RETAINED_FRAMES: usize = 16;",
    ),
    (
        """fn audio_packet(seq: u64, pts_us: i64, duration_ms: u32, data: &[u8]) -> Vec<u8> {""",
        """#[derive(Deserialize)]
struct ControlMessage {
    #[serde(default)]
    t: String,
    #[serde(default)]
    seq: u32,
    #[serde(default)]
    idx: Vec<u16>,
    #[serde(default)]
    kbps: u32,
}

fn send_video_fragments(
    connection: &wtransport::Connection,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
) -> bool {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    if total == 0 || total > u16::MAX as usize {
        return true;
    }
    for index in 0..total {
        let start = index * FRAGMENT_SIZE;
        let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
        let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
        buffer.extend_from_slice(&data[start..end]);
        if connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}

fn resend_video_fragments(
    connection: &wtransport::Connection,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    indexes: &[u16],
) -> bool {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    for &index in indexes {
        let index = index as usize;
        if index >= total {
            continue;
        }
        let start = index * FRAGMENT_SIZE;
        let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
        let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
        buffer.extend_from_slice(&data[start..end]);
        if connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}

fn audio_packet(seq: u64, pts_us: i64, duration_ms: u32, data: &[u8]) -> Vec<u8> {""",
    ),
    (
        """    let fallback_origin = AtomicI64::new(0);

    loop {""",
        """    let fallback_origin = AtomicI64::new(0);
    // (seq, absolute pts_us, frame) 保留最近若干帧用于 NACK 重传
    let mut retained: VecDeque<(u32, i64, Arc<EncodedVideoFrame>)> = VecDeque::new();

    loop {""",
    ),
    (
        """                        if payload.first() == Some(&MSG_CONTROL) {
                            let text = String::from_utf8_lossy(&payload[1..]);
                            let is_keyframe = text.contains("keyframe") || text.contains("\\"k\\"");
                            if is_keyframe {
                                let _ = state.stream_manager.request_keyframe().await;
                            }
                        }""",
        """                        if payload.first() == Some(&MSG_CONTROL) {
                            if let Ok(message) =
                                serde_json::from_slice::<ControlMessage>(&payload[1..])
                            {
                                match message.t.as_str() {
                                    "keyframe" | "k" => {
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }
                                    "nack" => {
                                        if let Some((_, pts_us, frame)) = retained
                                            .iter()
                                            .find(|(seq, _, _)| *seq == message.seq)
                                        {
                                            let _ = resend_video_fragments(
                                                &connection,
                                                message.seq,
                                                frame.is_keyframe,
                                                *pts_us,
                                                &frame.data,
                                                &message.idx,
                                            );
                                        }
                                    }
                                    _ => {}
                                }
                            }
                        }""",
    ),
    (
        """                let mut ok = true;
                for index in 0..total {
                    let start = index * FRAGMENT_SIZE;
                    let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
                    let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
                    buffer.extend_from_slice(&data[start..end]);
                    if connection.send_datagram(buffer).is_err() {
                        ok = false;
                        break;
                    }
                }
                if !ok {
                    break;
                }""",
        """                if !send_video_fragments(&connection, seq, key, pts_us, data) {
                    break;
                }
                retained.push_back((seq, pts_us, frame.clone()));
                while retained.len() > MAX_RETAINED_FRAMES {
                    retained.pop_front();
                }""",
    ),
    (
        """                        let _ = connection.send_datagram(packet);""",
        """                        // 发两份，客户端按 seq 去重；单包丢失时仍可用
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet);""",
    ),
], marker="MAX_RETAINED_FRAMES")

# ---- 前端 ----
patch("web/src/composables/useH264Direct.ts", [
    (
        """const MSG_VIDEO = 0
const MSG_AUDIO = 1
const MSG_CONTROL = 2""",
        """const MSG_VIDEO = 0
const MSG_AUDIO = 1
const MSG_CONTROL = 2
const NACK_SWEEP_MS = 30
const NACK_FIRST_MS = 35
const NACK_TIMEOUT_MS = 250
const MAX_NACK_ATTEMPTS = 2""",
    ),
    (
        """  type QueuedFrame = { frame: VideoFrame; ptsMs: number }
  const frameQueue: QueuedFrame[] = []
  let drawRaf: number | null = null""",
        """  type QueuedFrame = { frame: VideoFrame; ptsMs: number }
  const frameQueue: QueuedFrame[] = []
  let drawRaf: number | null = null

  type WtPart = {
    total: number
    parts: (Uint8Array | undefined)[]
    key: boolean
    pts: number
    received: number
    firstSeen: number
    nacks: number
  }
  let wtReassembly = new Map<number, WtPart>()
  let nackTimer: number | null = null
  let lastAudioSeq = -1""",
    ),
    (
        """  function requestKeyframe() {
    if (wtWriter) {
      wtWriter.write(new TextEncoder().encode('K')).catch(() => {})
      return
    }""",
        """  function sendControl(message: unknown) {
    if (!wtWriter) return
    try {
      const json = new TextEncoder().encode(JSON.stringify(message))
      const buffer = new Uint8Array(1 + json.length)
      buffer[0] = MSG_CONTROL
      buffer.set(json, 1)
      void wtWriter.write(buffer).catch(() => {})
    } catch {
      /* ignore */
    }
  }

  function requestKeyframe() {
    if (wtWriter) {
      sendControl({ t: 'keyframe' })
      return
    }""",
    ),
    (
        """  async function readDatagrams() {
    if (!wt) return
    const reader = wt.datagrams.readable.getReader()
    const reassembly = new Map<
      number,
      { total: number; parts: (Uint8Array | undefined)[]; key: boolean; pts: number; received: number }
    >()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (!value || value.byteLength < 1) continue

        const type = value[0]
        if (type === MSG_AUDIO) {
          if (value.byteLength <= WT_AUDIO_HEADER) continue
          const audioView = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const ptsUs = Number(audioView.getBigInt64(5))
          if (!transportAudio.value) {
            transportAudio.value = true
            setTransportAudioActive(true)
          }
          getAudioPlayer().pushDirectPacket(value.subarray(WT_AUDIO_HEADER), ptsUs)
          continue
        }
        if (type === MSG_CONTROL) continue
        if (type !== MSG_VIDEO || value.byteLength <= WT_VIDEO_HEADER) continue

        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(1)
        const index = dv.getUint16(5)
        const total = dv.getUint16(7)
        const key = (dv.getUint8(9) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(13))
        const chunk = value.subarray(WT_VIDEO_HEADER)

        let entry = reassembly.get(seq)
        if (!entry) {
          entry = { total, parts: new Array(total), key, pts, received: 0 }
          reassembly.set(seq, entry)
        }
        if (!entry.parts[index]) {
          entry.parts[index] = chunk
          entry.received += 1
        }
        if (entry.received === entry.total) {
          let length = 0
          for (const part of entry.parts) length += part?.length ?? 0
          const data = new Uint8Array(length)
          let offset = 0
          for (const part of entry.parts) {
            if (!part) continue
            data.set(part, offset)
            offset += part.length
          }
          reassembly.delete(seq)
          handleFrame(entry.key, entry.pts, data)
        }
        if (reassembly.size > 64) {
          const oldest = reassembly.keys().next().value
          if (oldest !== undefined) reassembly.delete(oldest)
        }
      }
    } catch {
      /* closed */
    }
  }""",
        """  function sweepNack() {
    const now = performance.now()
    for (const [seq, entry] of wtReassembly) {
      if (entry.received === entry.total) continue
      const age = now - entry.firstSeen
      if (age > NACK_TIMEOUT_MS) {
        // 参考链已断：丢掉这一帧，立刻要关键帧
        wtReassembly.delete(seq)
        dropped += 1
        stats.value.dropped = dropped
        needKeyframe = true
        requestKeyframe()
        continue
      }
      if (age > NACK_FIRST_MS && entry.nacks < MAX_NACK_ATTEMPTS) {
        const missing: number[] = []
        for (let i = 0; i < entry.total; i++) {
          if (!entry.parts[i]) missing.push(i)
        }
        if (missing.length) {
          entry.nacks += 1
          sendControl({ t: 'nack', seq, idx: missing })
        }
      }
    }
  }

  function startNackSweep() {
    if (nackTimer !== null) return
    nackTimer = window.setInterval(sweepNack, NACK_SWEEP_MS)
  }

  function stopNackSweep() {
    if (nackTimer !== null) {
      window.clearInterval(nackTimer)
      nackTimer = null
    }
    wtReassembly.clear()
  }

  async function readDatagrams() {
    if (!wt) return
    const reader = wt.datagrams.readable.getReader()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (!value || value.byteLength < 1) continue

        const type = value[0]
        if (type === MSG_AUDIO) {
          if (value.byteLength <= WT_AUDIO_HEADER) continue
          const audioView = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const seq = audioView.getUint32(1)
          if (seq === lastAudioSeq) continue
          lastAudioSeq = seq
          const ptsUs = Number(audioView.getBigInt64(5))
          if (!transportAudio.value) {
            transportAudio.value = true
            setTransportAudioActive(true)
          }
          getAudioPlayer().pushDirectPacket(value.subarray(WT_AUDIO_HEADER), ptsUs)
          continue
        }
        if (type === MSG_CONTROL) continue
        if (type !== MSG_VIDEO || value.byteLength <= WT_VIDEO_HEADER) continue

        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(1)
        const index = dv.getUint16(5)
        const total = dv.getUint16(7)
        const key = (dv.getUint8(9) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(13))
        const chunk = value.subarray(WT_VIDEO_HEADER)

        let entry = wtReassembly.get(seq)
        if (!entry) {
          entry = {
            total,
            parts: new Array(total),
            key,
            pts,
            received: 0,
            firstSeen: performance.now(),
            nacks: 0,
          }
          wtReassembly.set(seq, entry)
        }
        if (!entry.parts[index]) {
          entry.parts[index] = chunk
          entry.received += 1
        }
        if (entry.received === entry.total) {
          let length = 0
          for (const part of entry.parts) length += part?.length ?? 0
          const data = new Uint8Array(length)
          let offset = 0
          for (const part of entry.parts) {
            if (!part) continue
            data.set(part, offset)
            offset += part.length
          }
          wtReassembly.delete(seq)
          handleFrame(entry.key, entry.pts, data)
        }
        if (wtReassembly.size > 64) {
          const oldest = wtReassembly.keys().next().value
          if (oldest !== undefined) wtReassembly.delete(oldest)
        }
      }
    } catch {
      /* closed */
    }
  }""",
    ),
    (
        """      wtWriter = wt.datagrams.writable.getWriter()
      await wtWriter.write(new TextEncoder().encode(token.token))
      void readDatagrams()""",
        """      wtWriter = wt.datagrams.writable.getWriter()
      await wtWriter.write(new TextEncoder().encode(token.token))
      startNackSweep()
      void readDatagrams()""",
    ),
    (
        """    resetMediaClock()
    transportAudio.value = false
    setTransportAudioActive(false)""",
        """    stopNackSweep()
    resetMediaClock()
    lastAudioSeq = -1
    transportAudio.value = false
    setTransportAudioActive(false)""",
    ),
], marker="MAX_NACK_ATTEMPTS")

print("直连丢包恢复（阶段 2）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
