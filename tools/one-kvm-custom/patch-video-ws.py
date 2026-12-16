"""注册 /api/ws/video 路由(H.264 直连 WebSocket)。"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"


def patch(rel, old, new, label):
    p = ROOT / rel
    t = p.read_text()
    if new in t:
        print(f"SKIP {label}")
        return
    if old not in t:
        print(f"FAIL {label}")
        sys.exit(1)
    p.write_text(t.replace(old, new, 1))
    print(f"OK   {label}")


patch(
    "src/web/mod.rs",
    "mod ws;",
    "mod video_ws;\nmod ws;",
    "web/mod.rs mod video_ws",
)

patch(
    "src/web/mod.rs",
    "pub use ws::ws_handler;",
    "pub use video_ws::video_ws_handler;\npub use ws::ws_handler;",
    "web/mod.rs export",
)

patch(
    "src/web/routes.rs",
    "use super::ws::ws_handler;",
    "use super::video_ws::video_ws_handler;\nuse super::ws::ws_handler;",
    "routes.rs import",
)

patch(
    "src/web/routes.rs",
    '        .route("/ws/hid", any(ws_hid_handler))',
    '        .route("/ws/hid", any(ws_hid_handler))\n        // H.264 直连(WebCodecs)—— 不经过 WebRTC/ICE\n        .route("/ws/video", any(video_ws_handler))',
    "routes.rs route",
)

print("done")
