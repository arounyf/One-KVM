"""去掉 TURN 中继:后端不再把 TURN 下发给浏览器/设备,前端把私有网段当直连。

改动:
1. src/web/handlers/webrtc.rs      —— /webrtc/ice-servers 不再返回 TURN
2. src/webrtc/universal_session.rs —— 设备侧 PeerConnection 不再加入 TURN
3. web/src/composables/useWebRTC.ts—— 私有/overlay 网段(含 100.64/10、172.16/12)直接 host-only

幂等:重复执行不会重复修改。
"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"


def patch(rel, old, new, label):
    p = ROOT / rel
    t = p.read_text()
    if new in t:
        print(f"SKIP {label} (already patched)")
        return
    if old not in t:
        print(f"FAIL {label}: pattern not found")
        sys.exit(1)
    p.write_text(t.replace(old, new, 1))
    print(f"OK   {label}")


# 1) 浏览器 ICE servers:去掉 TURN
patch(
    "src/web/handlers/webrtc.rs",
    """        if let Some(turn) = turn_server {
            let username = config.stream.turn_username.clone();
            let credential = config.stream.turn_password.clone();
            if username.is_some() && credential.is_some() {
                ice_servers.push(IceServerInfo {
                    urls: vec![turn.to_string()],
                    username,
                    credential,
                });
            }
        }""",
    """        // 定制版:不下发 TURN。用户网络已通(能打开后台)时不需要中继,
        // 下发 TURN 只会让浏览器在直连失败时静默走中继,产生大流量。
        let _ = turn_server;""",
    "webrtc.rs: drop TURN from ice-servers",
)

# 2) 设备侧 PeerConnection:忽略 TURN
patch(
    "src/webrtc/universal_session.rs",
    """        for turn in &config.webrtc.turn_servers {
            // Skip TURN servers without credentials (webrtc-rs requires them)
            if turn.username.is_empty() || turn.credential.is_empty() {
                warn!(
                    "Skipping TURN server {:?} - credentials required but missing",
                    turn.urls
                );
                continue;
            }
            ice_servers.push(RTCIceServer {
                urls: turn.urls.clone(),
                username: turn.username.clone(),
                credential: turn.credential.clone(),
            });
        }""",
    """        // 定制版:设备侧不再加入 TURN 服务器,只保留 STUN(可选)。
        // 没有 relay 候选,ICE 只能走 host/srflx 直连。
        if !config.webrtc.turn_servers.is_empty() {
            info!(
                "Ignoring {} TURN server(s): relay removed in custom build",
                config.webrtc.turn_servers.len()
            );
        }""",
    "universal_session.rs: drop TURN from peer connection",
)

# 3) 前端:私有/overlay 网段一律 host-only
patch(
    "web/src/composables/useWebRTC.ts",
    """  const isLocalConnection = typeof window !== 'undefined' &&
    (window.location.hostname === 'localhost' ||
     window.location.hostname === '127.0.0.1' ||
     window.location.hostname.startsWith('192.168.') ||
     window.location.hostname.startsWith('10.'))""",
    """  const host = typeof window !== 'undefined' ? window.location.hostname : ''
  const isLocalConnection =
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host === '::1' ||
    host === '[::1]' ||
    /^192\\.168\\./.test(host) ||
    /^10\\./.test(host) ||
    /^172\\.(1[6-9]|2\\d|3[01])\\./.test(host) ||
    /^100\\.(6[4-9]|[7-9]\\d|1[01]\\d|12[0-7])\\./.test(host) ||
    /^169\\.254\\./.test(host) ||
    host.endsWith('.local') ||
    host.includes(':')""",
    "useWebRTC.ts: private/overlay hosts -> host candidates only",
)

print("done")
