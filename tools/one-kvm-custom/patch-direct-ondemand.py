"""pacing/FEC 按需启用：只有检测到丢包才开。

好网络下 pacing 限速 + FEC 25% 冗余会推高实际占用；一旦超过限速，
发送队列持续积压，延迟越滚越大（帧数统计仍正常，但体感极卡）。
改为：
- 默认不 pacing、不发 FEC、短帧不双发，和优化前一致
- 收到 NACK 后 5 秒内启用 pacing + FEC；5 秒无 NACK 自动关闭
- 关键帧请求不再触发 FEC/pacing

用法：
    python3 tools/one-kvm-custom/patch-direct-ondemand.py [仓库根目录]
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
        "use std::sync::atomic::{AtomicI64, AtomicU32, AtomicU64, Ordering};",
        "use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU32, AtomicU64, Ordering};",
    ),
    (
        """async fn run_pacer(
    connection: wtransport::Connection,
    mut rx: mpsc::UnboundedReceiver<PaceItem>,
    kbps: Arc<AtomicU32>,
) {""",
        """async fn run_pacer(
    connection: wtransport::Connection,
    mut rx: mpsc::UnboundedReceiver<PaceItem>,
    kbps: Arc<AtomicU32>,
    pacing_active: Arc<AtomicBool>,
    last_nack_ms: Arc<AtomicU64>,
) {""",
    ),
    (
        """            _ = ticker.tick() => {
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
            }""",
        """            _ = ticker.tick() => {
                // 只有最近 5 秒发生过丢包才限速；否则直接排空（最低延迟）
                let active = pacing_active.load(Ordering::Relaxed)
                    && crate::utils::clock::elapsed_ms()
                        - last_nack_ms.load(Ordering::Relaxed) as i64
                        < 5000;
                if !active {
                    pacing_active.store(false, Ordering::Relaxed);
                    budget = 0.0;
                    while let Some(buffer) = queue.pop_front() {
                        if connection.send_datagram(buffer).is_err() {
                            break;
                        }
                    }
                    continue;
                }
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
            }""",
    ),
    (
        """fn enqueue_video_fragments(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
) {""",
        """fn enqueue_video_fragments(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
    fec: bool,
) {""",
    ),
    (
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
    }""",
        """    for index in 0..total {
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Back(buffer.clone()));
        if duplicate {
            let _ = tx.send(PaceItem::Back(buffer));
        }
    }
    if fec && total > 3 {
        enqueue_fec_blocks(tx, seq, data, total);
    }""",
    ),
    (
        """    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let (pace_tx, pace_rx) = mpsc::unbounded_channel::<PaceItem>();
    {
        let pacer_connection = connection.clone();
        let pacer_kbps = paced_kbps.clone();
        tokio::spawn(async move {
            run_pacer(pacer_connection, pace_rx, pacer_kbps).await;
        });
    }""",
        """    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let pacing_active = Arc::new(AtomicBool::new(false));
    let last_nack_ms = Arc::new(AtomicU64::new(0));
    let (pace_tx, pace_rx) = mpsc::unbounded_channel::<PaceItem>();
    {
        let pacer_connection = connection.clone();
        let pacer_kbps = paced_kbps.clone();
        let pacer_active = pacing_active.clone();
        let pacer_last_nack = last_nack_ms.clone();
        tokio::spawn(async move {
            run_pacer(
                pacer_connection,
                pace_rx,
                pacer_kbps,
                pacer_active,
                pacer_last_nack,
            )
            .await;
        });
    }""",
    ),
    (
        """                                    "keyframe" | "k" => {
                                        lossy_until =
                                            Some(Instant::now() + Duration::from_secs(5));
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }""",
        """                                    "keyframe" | "k" => {
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }""",
    ),
    (
        """                                    "nack" => {
                                        nack_count += 1;
                                        lossy_until = Some(Instant::now() + Duration::from_secs(5));""",
        """                                    "nack" => {
                                        nack_count += 1;
                                        lossy_until = Some(Instant::now() + Duration::from_secs(5));
                                        last_nack_ms.store(
                                            crate::utils::clock::elapsed_ms() as u64,
                                            Ordering::Relaxed,
                                        );
                                        pacing_active.store(true, Ordering::Relaxed);""",
    ),
    (
        """                enqueue_video_fragments(&pace_tx, seq, key, pts_us, data, false);""",
        """                enqueue_video_fragments(
                    &pace_tx,
                    seq,
                    key,
                    pts_us,
                    data,
                    false,
                    lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false),
                );""",
    ),
], marker="pacing_active")

print("按需 pacing/FEC 补丁完成")
print("记得：run-docker-build.sh；package-custom-deb.sh")
