"""pacing 修正：关键帧不再走 datagram（只走 QUIC 可靠流）。

pacing 后启动时关键帧双份 datagram 形成巨大突发，被 paced 慢慢排队，
P 帧超过 400ms 超时被丢，诱发更多关键帧请求，形成积压循环。
关键帧已有可靠流，删除 datagram 双份，只保留 P 帧 pacing。

用法：
    python3 tools/one-kvm-custom/patch-direct-pacing2.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"
path = os.path.join(ROOT, "src/web/wt_video.rs")
s = open(path, encoding="utf-8").read()

if "关键帧只走可靠流" in s:
    print("[SKIP] wt_video.rs（已打过）")
    sys.exit(0)

old = """                if key {
                    // 丢包期间：IDR 同时走 datagram（双份）和可靠流，谁先齐先解
                    let lossy = lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false);
                    if lossy {
                        enqueue_video_fragments(&pace_tx, seq, true, pts_us, data, true);
                        retained.push_back((seq, pts_us, frame.clone()));
                        while retained.len() > MAX_RETAINED_FRAMES {
                            retained.pop_front();
                        }
                    }
                    // 关键帧流写独立 task"""
new = """                if key {
                    // 关键帧只走可靠流（pacing 下 datagram 突发会挤死 P 帧）
                    // 关键帧流写独立 task"""

n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL] keyframe anchor {n}")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] wt_video.rs 关键帧只走可靠流")
print("记得：run-docker-build.sh；package-custom-deb.sh")
