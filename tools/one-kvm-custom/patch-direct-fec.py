"""直连 H.264 FEC（XOR 单丢恢复）。

- P 帧分片：每 4 个数据片加 1 个 XOR 校验片（type 4），客户端可本地恢复
  单丢片，不必等 NACK 往返
- 短帧（≤3 片）改为每片发两份，避免校验片开销
- 视频头 21 字节里的 3 个保留字节改为 frame_len（24 位），供校验片恢复
  时确定最后一片的真实长度

协议：
type 4 FEC:
  [4][seq u32][block u16][count u8][total u16][frame_len u32][parity 1100B]

用法：
    python3 tools/one-kvm-custom/patch-direct-fec.py [仓库根目录]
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


# ---- 服务端 ----
patch("src/web/wt_video.rs", [
    (
        "const MSG_KEYFRAME: u8 = 3;",
        "const MSG_KEYFRAME: u8 = 3;\nconst MSG_FEC: u8 = 4;\nconst FEC_BLOCK: usize = 4;",
    ),
    (
        """fn video_header(seq: u32, index: u16, total: u16, key: bool, pts_us: i64) -> Vec<u8> {""",
        """fn video_header(
    seq: u32,
    index: u16,
    total: u16,
    key: bool,
    pts_us: i64,
    frame_len: u32,
) -> Vec<u8> {""",
    ),
    (
        """    buffer.push(if key { 1 } else { 0 });
    buffer.extend_from_slice(&[0u8; 3]);
    buffer.extend_from_slice(&pts_us.to_be_bytes());""",
        """    buffer.push(if key { 1 } else { 0 });
    let len = frame_len & 0x00ff_ffff;
    buffer.extend_from_slice(&[(len >> 16) as u8, (len >> 8) as u8, len as u8]);
    buffer.extend_from_slice(&pts_us.to_be_bytes());""",
    ),
    (
        """    let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
    buffer.extend_from_slice(&data[start..end]);
    buffer
}""",
        """    let mut buffer = video_header(
        seq,
        index as u16,
        total as u16,
        key,
        pts_us,
        data.len() as u32,
    );
    buffer.extend_from_slice(&data[start..end]);
    buffer
}

fn fec_packet(
    seq: u32,
    block: usize,
    count: usize,
    total: usize,
    frame_len: u32,
    parity: &[u8],
) -> Vec<u8> {
    let mut buffer = Vec::with_capacity(14 + parity.len());
    buffer.push(MSG_FEC);
    buffer.extend_from_slice(&seq.to_be_bytes());
    buffer.extend_from_slice(&(block as u16).to_be_bytes());
    buffer.push(count as u8);
    buffer.extend_from_slice(&(total as u16).to_be_bytes());
    buffer.extend_from_slice(&frame_len.to_be_bytes());
    buffer.extend_from_slice(parity);
    buffer
}

fn enqueue_fec_blocks(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    data: &[u8],
    total: usize,
) {
    let frame_len = data.len() as u32;
    let mut block = 0usize;
    while block * FEC_BLOCK < total {
        let start_index = block * FEC_BLOCK;
        let count = FEC_BLOCK.min(total - start_index);
        let mut parity = vec![0u8; FRAGMENT_SIZE];
        for offset in 0..count {
            let index = start_index + offset;
            let start = index * FRAGMENT_SIZE;
            let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
            let chunk = &data[start..end];
            for (i, byte) in chunk.iter().enumerate() {
                parity[i] ^= byte;
            }
        }
        let buffer = fec_packet(seq, block, count, total, frame_len, &parity);
        let _ = tx.send(PaceItem::Back(buffer));
        block += 1;
    }
}""",
    ),
    (
        """    for index in 0..total {
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Back(buffer.clone()));
        if duplicate {
            let _ = tx.send(PaceItem::Back(buffer));
        }
    }
}""",
        """    let short_frame = total <= 3;
    for index in 0..total {
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Back(buffer.clone()));
        if duplicate || short_frame {
            let _ = tx.send(PaceItem::Back(buffer));
        }
    }
    if total > 3 {
        enqueue_fec_blocks(tx, seq, data, total);
    }
}""",
    ),
], marker="MSG_FEC")

# ---- 客户端 ----
patch("web/src/composables/useH264Direct.ts", [
    (
        "const MSG_KEYFRAME = 3\nconst KEYFRAME_HEADER = 17",
        "const MSG_KEYFRAME = 3\nconst MSG_FEC = 4\nconst KEYFRAME_HEADER = 17\nconst WT_FEC_HEADER = 14\nconst FEC_BLOCK = 4",
    ),
    (
        """  type WtPart = {
    total: number
    parts: (Uint8Array | undefined)[]
    key: boolean
    pts: number
    received: number
    firstSeen: number
    nacks: number
  }""",
        """  type WtPart = {
    total: number
    parts: (Uint8Array | undefined)[]
    key: boolean
    pts: number
    received: number
    firstSeen: number
    nacks: number
    frameLen: number
    parities: Map<number, { count: number; data: Uint8Array }>
  }""",
    ),
    (
        """  function startNackSweep() {""",
        """  function xorInto(target: Uint8Array, source: Uint8Array) {
    for (let i = 0; i < source.length && i < target.length; i++) {
      target[i]! ^= source[i]!
    }
  }

  /** 尝试用校验片恢复每个块里的单丢片；返回该帧是否已完整。 */
  function tryRecover(entry: WtPart): boolean {
    for (const [block, parity] of entry.parities) {
      const startIndex = block * FEC_BLOCK
      const missing: number[] = []
      for (let offset = 0; offset < parity.count; offset++) {
        const index = startIndex + offset
        if (index < entry.total && !entry.parts[index]) missing.push(index)
      }
      if (missing.length !== 1 || entry.frameLen <= 0) continue
      const index = missing[0]!
      const recovered = new Uint8Array(parity.data)
      for (let offset = 0; offset < parity.count; offset++) {
        const other = startIndex + offset
        if (other === index) continue
        const part = entry.parts[other]
        if (part) xorInto(recovered, part)
      }
      const start = index * 1100
      const length = Math.max(0, Math.min(1100, entry.frameLen - start))
      entry.parts[index] = recovered.subarray(0, length)
      entry.received += 1
    }
    return entry.received === entry.total
  }

  function startNackSweep() {""",
    ),
    (
        """  let lastDecodedPts = -1""",
        """  let lastDecodedPts = -1
  let lastDecodedSeq = -1""",
    ),
    (
        """        const type = value[0]
        if (type === MSG_AUDIO) {""",
        """        const type = value[0]
        if (type === MSG_AUDIO) {""",
    ),
    (
        """        if (type === MSG_CONTROL) {""",
        """        if (type === MSG_FEC) {
          if (value.byteLength <= WT_FEC_HEADER) continue
          const fv = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const seq = fv.getUint32(1)
          if (seq <= lastDecodedSeq) continue
          const block = fv.getUint16(5)
          const count = fv.getUint8(7)
          const total = fv.getUint16(8)
          const frameLen = fv.getUint32(10)
          let entry = wtReassembly.get(seq)
          if (!entry) {
            entry = {
              total,
              parts: new Array(total),
              key: false,
              pts: 0,
              received: 0,
              firstSeen: performance.now(),
              nacks: 0,
              frameLen,
              parities: new Map(),
            }
            wtReassembly.set(seq, entry)
          }
          entry.parities.set(block, { count, data: value.subarray(WT_FEC_HEADER) })
          if (tryRecover(entry) && entry.pts > 0) {
            let length = 0
            for (const part of entry.parts) length += part?.length ?? 0
            const full = new Uint8Array(length)
            let offset = 0
            for (const part of entry.parts) {
              if (!part) continue
              full.set(part, offset)
              offset += part.length
            }
            wtReassembly.delete(seq)
            lastDecodedSeq = seq
            handleFrame(entry.key, entry.pts, full)
          }
          continue
        }
        if (type === MSG_CONTROL) {""",
    ),
    (
        """        const key = (dv.getUint8(9) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(13))""",
        """        const key = (dv.getUint8(9) & 0x01) === 0x01
        const frameLen = (dv.getUint8(10) << 16) | (dv.getUint8(11) << 8) | dv.getUint8(12)
        const pts = Number(dv.getBigInt64(13))""",
    ),
    (
        """          entry = {
            total,
            parts: new Array(total),
            key,
            pts,
            received: 0,
            firstSeen: performance.now(),
            nacks: 0,
          }
          wtReassembly.set(seq, entry)""",
        """          entry = {
            total,
            parts: new Array(total),
            key,
            pts,
            received: 0,
            firstSeen: performance.now(),
            nacks: 0,
            frameLen,
            parities: new Map(),
          }
          wtReassembly.set(seq, entry)
        } else {
          entry.pts = entry.pts || pts
          entry.frameLen = frameLen""",
    ),
    (
        """        if (entry.received === entry.total) {""",
        """        if (tryRecover(entry)) {""",
    ),
    (
        """          wtReassembly.delete(seq)
          handleFrame(entry.key, entry.pts, data)""",
        """          wtReassembly.delete(seq)
          lastDecodedSeq = seq
          handleFrame(entry.key, entry.pts, data)""",
    ),
    (
        """    lastAudioSeq = -1
    lastDecodedPts = -1""",
        """    lastAudioSeq = -1
    lastDecodedPts = -1
    lastDecodedSeq = -1""",
    ),
    (
        """      // 该帧已经通过可靠流/其他路径解码：冗余 datagram 副本直接丢弃
      if (entry.pts <= lastDecodedPts) {""",
        """      // 该帧已经通过可靠流/其他路径解码：冗余 datagram 副本直接丢弃
      if (entry.pts > 0 && entry.pts <= lastDecodedPts) {""",
    ),
], marker="MSG_FEC")

# 旧的 send/reenter 函数也调用 video_header，补上 frame_len 参数
_path = os.path.join(ROOT, "src/web/wt_video.rs")
_s = open(_path, encoding="utf-8").read()
_s = _s.replace(
    "video_header(seq, index as u16, total as u16, key, pts_us)",
    "video_header(seq, index as u16, total as u16, key, pts_us, data.len() as u32)",
)
open(_path, "w", encoding="utf-8", newline="
").write(_s)
print("legacy video_header calls fixed")

print("直连 FEC（XOR 单丢恢复）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
