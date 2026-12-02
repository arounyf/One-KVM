"""直连丢包恢复调优（阶段 2.1）。

20% UDP 丢包实测：NACK 生效但恢复不够（60 -> ~38fps）。
- 客户端：NACK 更早（20ms）、更多次（4 次）、超时放宽到 400ms
- 客户端：自动关键帧请求节流 250ms，避免丢包时 IDR 风暴
- 服务端：重传分片发两份；丢包检测后关键帧分片也发两份
- 服务端：音频由两份改为三份（20% 丢包下丢音频概率 0.8%）

用法：
    python3 tools/one-kvm-custom/patch-direct-loss-tune.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/one-kvm"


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
        """fn send_video_fragments(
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
}""",
        """fn send_video_fragments(
    connection: &wtransport::Connection,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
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
        if connection.send_datagram(buffer.clone()).is_err() {
            return false;
        }
        if duplicate && connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}""",
    ),
    (
        """        if connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}

fn audio_packet""",
        """        if connection.send_datagram(buffer.clone()).is_err() {
            return false;
        }
        if connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}

fn audio_packet""",
    ),
    (
        """    let mut retained: VecDeque<(u32, i64, Arc<EncodedVideoFrame>)> = VecDeque::new();""",
        """    let mut retained: VecDeque<(u32, i64, Arc<EncodedVideoFrame>)> = VecDeque::new();
    // 最近收到过 NACK：在这段时间内关键帧分片也发两份
    let mut lossy_until: Option<Instant> = None;
    let mut nack_count = 0u64;""",
    ),
    (
        """                                    "nack" => {
                                        if let Some((_, pts_us, frame)) = retained""",
        """                                    "nack" => {
                                        nack_count += 1;
                                        lossy_until = Some(Instant::now() + Duration::from_secs(5));
                                        if let Some((_, pts_us, frame)) = retained""",
    ),
    (
        """                if !send_video_fragments(&connection, seq, key, pts_us, data) {
                    break;
                }""",
        """                let duplicate_key = key
                    && lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false);
                if !send_video_fragments(&connection, seq, key, pts_us, data, duplicate_key) {
                    break;
                }""",
    ),
    (
        """                        // 发两份，客户端按 seq 去重；单包丢失时仍可用
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet);""",
        """                        // 发三份，客户端按 seq 去重；20% 丢包下丢音频概率 0.8%
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet);""",
    ),
], marker="duplicate_key")

patch("web/src/composables/useH264Direct.ts", [
    (
        """const NACK_SWEEP_MS = 30
const NACK_FIRST_MS = 35
const NACK_TIMEOUT_MS = 250
const MAX_NACK_ATTEMPTS = 2""",
        """const NACK_SWEEP_MS = 15
const NACK_FIRST_MS = 20
const NACK_TIMEOUT_MS = 400
const MAX_NACK_ATTEMPTS = 4
const KEYFRAME_THROTTLE_MS = 250""",
    ),
    (
        """  function requestKeyframe() {
    if (wtWriter) {
      sendControl({ t: 'keyframe' })
      return
    }""",
        """  let lastKeyframeAt = -KEYFRAME_THROTTLE_MS

  function requestKeyframe() {
    const now = performance.now()
    if (now - lastKeyframeAt < KEYFRAME_THROTTLE_MS) return
    lastKeyframeAt = now
    if (wtWriter) {
      sendControl({ t: 'keyframe' })
      return
    }""",
    ),
], marker="KEYFRAME_THROTTLE_MS")

print("丢包恢复调优（阶段 2.1）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
