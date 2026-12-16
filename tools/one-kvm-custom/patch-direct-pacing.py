"""直连 H.264 阶段 3：发送端 pacing。

问题：一帧的所有分片（以及丢包时双份关键帧）瞬间塞进 QUIC，形成突发，
拥塞控制把这些突发当拥塞，丢包/乱序更严重，抖动缓冲被撑爆。

改法：
- 视频 datagram 进发送队列，由独立 task 按当前 ABR 码率匀速发送
  （2ms 一档，1.25 倍余量，预算上限 16KB 防突发）
- NACK 重传插队到队首，优先发送
- ABR 码率变化时同步更新发送速率
- 音频仍直发（数据量小、延迟敏感）

用法：
    python3 tools/one-kvm-custom/patch-direct-pacing.py [仓库根目录]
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
        "use std::sync::atomic::{AtomicI64, AtomicU64, Ordering};",
        "use std::sync::atomic::{AtomicI64, AtomicU32, AtomicU64, Ordering};",
    ),
    (
        "use tracing::{debug, info, warn};",
        "use tokio::sync::mpsc;\nuse tracing::{debug, info, warn};",
    ),
    (
        "const MAX_RETAINED_FRAMES: usize = 16;",
        "const MAX_RETAINED_FRAMES: usize = 16;\n"
        "const PACE_TICK_MS: u64 = 2;\n"
        "const PACE_OVERHEAD: f64 = 1.25;\n"
        "const PACE_BUDGET_CAP: f64 = 16384.0;\n"
        "const PACE_QUEUE_LIMIT: usize = 4096;",
    ),
    (
        """fn send_video_fragments(""",
        """enum PaceItem {
    Back(Vec<u8>),
    Front(Vec<u8>),
}

async fn run_pacer(
    connection: wtransport::Connection,
    mut rx: mpsc::UnboundedReceiver<PaceItem>,
    kbps: Arc<AtomicU32>,
) {
    let mut ticker = tokio::time::interval(Duration::from_millis(PACE_TICK_MS));
    ticker.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    let mut queue: VecDeque<Vec<u8>> = VecDeque::new();
    let mut budget = 0f64;

    loop {
        tokio::select! {
            item = rx.recv() => {
                match item {
                    Some(PaceItem::Back(buffer)) => queue.push_back(buffer),
                    Some(PaceItem::Front(buffer)) => queue.push_front(buffer),
                    None => break,
                }
                while queue.len() > PACE_QUEUE_LIMIT {
                    queue.pop_front();
                }
            }
            _ = ticker.tick() => {
                let rate_bytes_per_sec =
                    kbps.load(Ordering::Relaxed).max(300) as f64 * 1000.0 / 8.0 * PACE_OVERHEAD;
                budget += rate_bytes_per_sec * (PACE_TICK_MS as f64 / 1000.0);
                if budget > PACE_BUDGET_CAP {
                    budget = PACE_BUDGET_CAP;
                }
                while budget > 0.0 {
                    let Some(buffer) = queue.pop_front() else { break };
                    budget -= buffer.len() as f64;
                    if connection.send_datagram(buffer).is_err() {
                        // 拥塞队列满：丢弃这一片，由客户端 NACK 补
                    }
                }
            }
        }
    }
}

fn video_fragment(
    seq: u32,
    index: usize,
    total: usize,
    key: bool,
    pts_us: i64,
    data: &[u8],
) -> Vec<u8> {
    let start = index * FRAGMENT_SIZE;
    let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
    let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
    buffer.extend_from_slice(&data[start..end]);
    buffer
}

fn enqueue_video_fragments(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
) {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    if total == 0 || total > u16::MAX as usize {
        return;
    }
    for index in 0..total {
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Back(buffer.clone()));
        if duplicate {
            let _ = tx.send(PaceItem::Back(buffer));
        }
    }
}

fn enqueue_retransmit(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    indexes: &[u16],
) {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    for &index in indexes {
        let index = index as usize;
        if index >= total {
            continue;
        }
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Front(buffer.clone()));
        // 重传双份
        let _ = tx.send(PaceItem::Front(buffer));
    }
}

fn send_video_fragments(""",
    ),
    (
        """    let mut lossy_until: Option<Instant> = None;
    let mut nack_count = 0u64;""",
        """    let mut lossy_until: Option<Instant> = None;
    let mut nack_count = 0u64;

    let initial_kbps = state
        .stream_manager
        .video_bitrate_kbps()
        .await
        .unwrap_or(4000)
        .max(300);
    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let (pace_tx, pace_rx) = mpsc::unbounded_channel::<PaceItem>();
    {
        let pacer_connection = connection.clone();
        let pacer_kbps = paced_kbps.clone();
        tokio::spawn(async move {
            run_pacer(pacer_connection, pace_rx, pacer_kbps).await;
        });
    }""",
    ),
    (
        """                                        if let Some((_, pts_us, frame)) = retained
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
                                        }""",
        """                                        if let Some((_, pts_us, frame)) = retained
                                            .iter()
                                            .find(|(seq, _, _)| *seq == message.seq)
                                        {
                                            enqueue_retransmit(
                                                &pace_tx,
                                                message.seq,
                                                frame.is_keyframe,
                                                *pts_us,
                                                &frame.data,
                                                &message.idx,
                                            );
                                        }""",
    ),
    (
        """                                        let kbps = message.kbps.clamp(256, 20000);
                                        info!("webtransport: ABR bitrate -> {kbps} kbps");""",
        """                                        let kbps = message.kbps.clamp(256, 20000);
                                        info!("webtransport: ABR bitrate -> {kbps} kbps");
                                        paced_kbps.store(kbps, Ordering::Relaxed);""",
    ),
    (
        """                    if lossy {
                        let _ =
                            send_video_fragments(&connection, seq, true, pts_us, data, true);
                        retained.push_back((seq, pts_us, frame.clone()));""",
        """                    if lossy {
                        enqueue_video_fragments(&pace_tx, seq, true, pts_us, data, true);
                        retained.push_back((seq, pts_us, frame.clone()));""",
    ),
    (
        """                let duplicate_key = false;
                if !send_video_fragments(&connection, seq, key, pts_us, data, duplicate_key) {
                    break;
                }
                retained.push_back((seq, pts_us, frame.clone()));""",
        """                enqueue_video_fragments(&pace_tx, seq, key, pts_us, data, false);
                retained.push_back((seq, pts_us, frame.clone()));""",
    ),
], marker="run_pacer")

print("发送端 pacing（阶段 3）补丁完成")
print("记得：run-docker-build.sh；package-custom-deb.sh")
