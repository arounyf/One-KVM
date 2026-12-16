"""新会话开始时恢复编码码率到预设上限。

ABR 下调的码率会留在共享编码器上；客户端新会话只收到 maxbitrate=4000，
不会主动“升到”4000（它以为已经是 4000），导致后续一直低码率。
在会话建立、下发 maxbitrate 时同时把编码器恢复到该上限。

用法：
    python3 tools/one-kvm-custom/patch-direct-abr-reset.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"
path = os.path.join(ROOT, "src/web/wt_video.rs")
s = open(path, encoding="utf-8").read()

if "恢复编码码率到预设上限" in s:
    print("[SKIP] wt_video.rs（已打过）")
    sys.exit(0)

old = """        let _ = connection.send_datagram(buffer);
        info!("webtransport: session {session_id} max bitrate {max_kbps} kbps");"""
new = """        let _ = connection.send_datagram(buffer);
        info!("webtransport: session {session_id} max bitrate {max_kbps} kbps");
        // 新会话恢复编码码率到预设上限（ABR 下调会留在共享编码器上）
        if let Err(error) = state
            .stream_manager
            .set_video_bitrate_kbps(max_kbps)
            .await
        {
            debug!("webtransport: restore bitrate {max_kbps} failed: {error}");
        }"""

n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL] anchor {n}")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] wt_video.rs 会话开始恢复码率")
print("记得：run-docker-build.sh；package-custom-deb.sh")
