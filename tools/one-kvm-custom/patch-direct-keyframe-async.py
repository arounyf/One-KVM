"""关键帧可靠流写入改为独立 task，避免阻塞主会话循环。

20% 丢包实测：IDR 写可靠流时 150KB 数据在 QUIC 流控下会 `await` 很久，
主循环被卡住，P 帧 datagram 全部延迟，解码帧数掉到个位数。
wtransport 的 Connection 可 Clone，改为 spawn 一个 task 发送关键帧流。

用法：
    python3 tools/one-kvm-custom/patch-direct-keyframe-async.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"
path = os.path.join(ROOT, "src/web/wt_video.rs")
s = open(path, encoding="utf-8").read()

if "关键帧流写独立 task" in s:
    print("[SKIP] wt_video.rs（已打过）")
    sys.exit(0)

old = """                    // 同时走 QUIC 可靠流：丢包由 QUIC 自动重传，避免 datagram 缺片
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
                    continue;"""

new = """                    // 关键帧流写独立 task：丢包时 QUIC 流控会长时间 await，
                    // 不能卡住主循环（否则 P 帧 datagram 全被堵住）
                    let keyframe_connection = connection.clone();
                    let keyframe_data = frame.data.clone();
                    let keyframe_len = data.len() as u32;
                    tokio::spawn(async move {
                        if let Ok(opening) = keyframe_connection.open_uni().await {
                            if let Ok(mut stream) = opening.await {
                                let mut header = Vec::with_capacity(17);
                                header.push(MSG_KEYFRAME);
                                header.extend_from_slice(&seq.to_be_bytes());
                                header.extend_from_slice(&pts_us.to_be_bytes());
                                header.extend_from_slice(&keyframe_len.to_be_bytes());
                                if stream.write_all(&header).await.is_ok()
                                    && stream.write_all(&keyframe_data).await.is_ok()
                                {
                                    let _ = stream.finish().await;
                                }
                            }
                        }
                    });
                    continue;"""

n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL] 关键帧流锚点 {n} 次")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] wt_video.rs 关键帧流写独立 task")
print("记得：run-docker-build.sh；package-custom-deb.sh")
