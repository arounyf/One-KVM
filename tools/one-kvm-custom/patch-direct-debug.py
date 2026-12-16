"""直连弱网诊断点（临时/可保留）。

- 服务端：会话开始时记录是否下发了码率上限；ABR 码率变更写 info 日志
- 前端：暴露 `window.__h264DirectDebug()`，返回 ABR 目标、丢帧计数、音频通道状态

用法：
    python3 tools/one-kvm-custom/patch-direct-debug.py [仓库根目录]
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
        """        let mut buffer = vec![MSG_CONTROL];
        buffer.extend_from_slice(json.as_bytes());
        let _ = connection.send_datagram(buffer);
    }""",
        """        let mut buffer = vec![MSG_CONTROL];
        buffer.extend_from_slice(json.as_bytes());
        let _ = connection.send_datagram(buffer);
        info!("webtransport: session {session_id} max bitrate {max_kbps} kbps");
    } else {
        warn!("webtransport: session {session_id} has no bitrate config for ABR");
    }""",
    ),
    (
        """                                    "bitrate" => {
                                        let kbps = message.kbps.clamp(256, 20000);""",
        """                                    "bitrate" => {
                                        let kbps = message.kbps.clamp(256, 20000);
                                        info!("webtransport: ABR bitrate -> {kbps} kbps");""",
    ),
], marker="max bitrate")

patch("web/src/composables/useH264Direct.ts", [
    (
        """  let stableWindows = 0""",
        """  let stableWindows = 0

  // 诊断用（不影响播放）：浏览器控制台执行 __h264DirectDebug()
  ;(window as any).__h264DirectDebug = () => ({
    maxBitrateKbps,
    targetBitrateKbps,
    dropped,
    lossFramesWindow,
    transportAudio: transportAudio.value,
  })""",
    ),
], marker="__h264DirectDebug")

print("直连弱网诊断点补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
