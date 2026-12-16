"""接入 WebTransport:依赖、模块、路由、启动。"""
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


# Cargo feature + dependency
patch(
    "Cargo.toml",
    '    "dep:windows-sys",\n]',
    '    "dep:windows-sys",\n    "dep:wtransport",\n]',
    "cargo feature",
)

patch(
    "Cargo.toml",
    "rcgen = { version = \"0.14\", optional = true }",
    "rcgen = { version = \"0.14\", optional = true }\nwtransport = { version = \"0.7\", optional = true, features = [\"self-signed\"] }",
    "cargo dependency",
)

# 模块声明
patch(
    "src/web/mod.rs",
    "mod video_ws;",
    "mod video_ws;\nmod wt_video;",
    "mod wt_video",
)

# 路由导入
patch(
    "src/web/routes.rs",
    "use super::video_ws::video_ws_handler;",
    "use super::video_ws::video_ws_handler;\nuse super::wt_video;",
    "routes import",
)

# 路由注册
patch(
    "src/web/routes.rs",
    '        .route("/ws", any(ws_handler))',
    '        .route("/ws", any(ws_handler))\n        // WebTransport:自签证书哈希 + 一次性连接 token\n        .route("/transport/cert-hash", get(wt_video::wt_cert_hash))\n        .route("/transport/wt-token", get(wt_video::wt_token))',
    "routes",
)

# 启动 QUIC 端点
p = ROOT / "src/web/routes.rs"
t = p.read_text()
if "wt_video::spawn(state.clone())" not in t:
    anchor = "pub fn create_router(state: Arc<AppState>) -> Router {"
    if anchor not in t:
        print("FAIL spawn anchor")
        sys.exit(1)
    t = t.replace(anchor, anchor + "\n    // WebTransport(QUIC)视频端点,幂等启动\n    wt_video::spawn(state.clone());\n", 1)
    p.write_text(t)
    print("OK   spawn")
else:
    print("SKIP spawn")

print("done")
