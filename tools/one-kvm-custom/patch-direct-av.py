"""直连 H.264：音频并入同一个 WebTransport 会话 + 统一时间基准（阶段 1）。

改动：
1. `src/utils/clock.rs`：进程启动时钟（视频/音频共用）
2. `OpusFrame` 增加 `pts_us`（编码时刻，与视频 PTS 同一时钟）
3. `SharedVideoPipeline` 暴露 `start_abs_us()`，WebTransport 把视频 PTS 换算成
   同一时钟的绝对微秒
4. 新增 WebTransport 协议 v2：
   - type 0 视频分片: [type][seq u32][idx u16][total u16][flags][rsv3][pts_us i64][data]
   - type 1 音频帧:   [type][seq u32][pts_us i64][duration_ms u16][flags][opus]
   - type 2 控制:     [type][json]（客户端 -> 服务端：keyframe）
5. 会话内同时转发视频与音频（音频来自 `state.audio.subscribe_opus()`）

WS 回退路径保持旧协议/旧音频通道不变。

用法：
    python3 tools/one-kvm-custom/patch-direct-av.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def write(rel, content, marker):
    path = os.path.join(ROOT, rel)
    if os.path.exists(path) and marker in open(path, encoding="utf-8").read():
        print(f"[SKIP] {rel}（已打过）")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8", newline="\n").write(content)
    print(f"[WRITE] {rel}")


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


# ---- 1) 共享时钟 ----
write("src/utils/clock.rs", """//! Process-wide monotonic clock shared by video and audio.

use std::sync::OnceLock;
use std::time::Instant;

static START: OnceLock<Instant> = OnceLock::new();

pub fn start() -> Instant {
    *START.get_or_init(Instant::now)
}

pub fn elapsed_us() -> i64 {
    start().elapsed().as_micros() as i64
}

pub fn elapsed_ms() -> i64 {
    elapsed_us() / 1000
}
""", "static START: OnceLock<Instant>")

patch("src/utils/mod.rs", [
    ("pub mod fs;", "pub mod clock;\npub mod fs;"),
], marker="pub mod clock;")

# ---- 2) 视频管线使用共享时钟，并暴露绝对起点 ----
path = os.path.join(ROOT, "src/video/pipeline/shared.rs")
s = open(path, encoding="utf-8").read()
if "PROCESS_START" in s:
    # 两处相同的 now 表达式，直接全替换；静态定义单独删
    s = s.replace(
        "let now = PROCESS_START.get_or_init(Instant::now).elapsed().as_nanos() as u64;",
        "let now = crate::utils::clock::start().elapsed().as_nanos() as u64;",
    )
    s = s.replace(
        "static PROCESS_START: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();",
        "",
    )
    s = s.replace(
        """        let current_ts_us = PROCESS_START
            .get_or_init(Instant::now)
            .elapsed()
            .as_micros() as i64;""",
        "        let current_ts_us = crate::utils::clock::elapsed_us();",
    )
    old = """        current_ts_us.saturating_sub(start_ts_us) / 1000
    }

    /// Stop the pipeline (non-blocking, does not wait for capture thread to exit)"""
    new = """        current_ts_us.saturating_sub(start_ts_us) / 1000
    }

    /// Pipeline start on the shared process clock (microseconds).
    pub(crate) fn start_abs_us(&self) -> i64 {
        self.pipeline_start_time_us.load(Ordering::Acquire)
    }

    /// Stop the pipeline (non-blocking, does not wait for capture thread to exit)"""
    n = s.count(old)
    if n != 1:
        sys.exit(f"[FAIL] shared.rs start_abs_us 锚点 {n} 次")
    s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("[OK] src/video/pipeline/shared.rs")
else:
    print("[SKIP] src/video/pipeline/shared.rs（已打过）")

# ---- 3) OpusFrame 增加时间戳 ----
patch("src/audio/encoder.rs", [
    (
        """pub struct OpusFrame {
    pub data: Bytes,
    pub duration_ms: u32,
    pub sequence: u64,
}""",
        """pub struct OpusFrame {
    pub data: Bytes,
    pub duration_ms: u32,
    pub sequence: u64,
    /// Capture time on the shared process clock (microseconds).
    pub pts_us: i64,
}""",
    ),
    (
        """        Ok(OpusFrame {
            data: Bytes::copy_from_slice(&self.output_buffer[..encoded_len]),
            duration_ms,
            sequence: self.frame_count - 1,
        })""",
        """        Ok(OpusFrame {
            data: Bytes::copy_from_slice(&self.output_buffer[..encoded_len]),
            duration_ms,
            sequence: self.frame_count - 1,
            pts_us: crate::utils::clock::elapsed_us(),
        })""",
    ),
], marker="pub pts_us: i64")

# 测试里的 OpusFrame 也要补字段
for rel in ("src/audio/streamer.rs", "src/web/audio_ws.rs"):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    changed = 0
    for old in (
        """                Arc::new(OpusFrame {
                    data: Bytes::from_static(&[1]),
                    duration_ms: 20,
                    sequence,
                })""",
        """            Arc::new(OpusFrame {
                data: Bytes::from_static(&[1]),
                duration_ms: 20,
                sequence: 0,
            })""",
        """        let frame = OpusFrame {
            data: Bytes::from(vec![1, 2, 3, 4, 5]),
            duration_ms: 20,
            sequence: 42,
        };""",
    ):
        if old in s:
            new = old.replace("sequence: 0,\n", "sequence: 0,\n                pts_us: 0,\n")
            new = new.replace("sequence,\n", "sequence,\n                    pts_us: 0,\n")
            new = new.replace("sequence: 42,\n", "sequence: 42,\n            pts_us: 0,\n")
            s = s.replace(old, new, 1)
            changed += 1
    if changed:
        open(path, "w", encoding="utf-8", newline="\n").write(s)
        print(f"[OK] {rel} 测试 OpusFrame +pts_us")

# ---- 4) 暴露管线起点给 WebTransport ----
patch("src/webrtc/webrtc_streamer.rs", [
    (
        """    /// Get pipeline statistics
    pub async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats> {""",
        """    /// Pipeline start on the shared process clock (microseconds).
    pub async fn pipeline_start_abs_us(&self) -> Option<i64> {
        if let Some(ref pipeline) = *self.video_pipeline.read().await {
            Some(pipeline.start_abs_us())
        } else {
            None
        }
    }

    /// Get pipeline statistics
    pub async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats> {""",
    ),
], marker="pub async fn pipeline_start_abs_us")

patch("src/video/traits.rs", [
    (
        "    async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats>;",
        "    async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats>;\n"
        "    async fn pipeline_start_abs_us(&self) -> Option<i64>;",
    ),
], marker="pipeline_start_abs_us")

patch("src/webrtc/webrtc_streamer.rs", [
    (
        """    async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats> {
        self.pipeline_stats().await
    }""",
        """    async fn pipeline_stats(&self) -> Option<SharedVideoPipelineStats> {
        self.pipeline_stats().await
    }

    async fn pipeline_start_abs_us(&self) -> Option<i64> {
        self.pipeline_start_abs_us().await
    }""",
    ),
], marker="async fn pipeline_start_abs_us(&self) -> Option<i64> {\n        self.pipeline_start_abs_us")

patch("src/video/stream_manager.rs", [
    (
        """    /// Subscribe to encoded video frames from the shared video pipeline""",
        """    /// Pipeline start on the shared process clock (microseconds).
    pub async fn video_start_abs_us(&self) -> Option<i64> {
        self.webrtc_streamer.pipeline_start_abs_us().await
    }

    /// Subscribe to encoded video frames from the shared video pipeline""",
    ),
], marker="pub async fn video_start_abs_us")

# ---- 5) WebTransport 协议 v2：音视频同会话 ----
write("src/web/wt_video.rs", r'''//! WebTransport(QUIC) 直连 H.264 + Opus（音视频同一会话）
//!
//! Datagram 协议 v2（大端）：
//!
//! ```text
//! type 0 视频分片:
//!   [0][seq u32][index u16][total u16][flags u8][rsv 3][pts_us i64][Annex-B 分片]
//! type 1 音频帧:
//!   [1][seq u32][pts_us i64][duration_ms u16][flags u8][Opus 数据]
//! type 2 控制(客户端->服务端):
//!   [2][utf-8 JSON]  例如 {"t":"keyframe"}
//! ```
//!
//! token 仍是会话建立后的第一条 datagram。`K` 兼容旧的关键帧请求。

use std::collections::HashMap;
use std::sync::atomic::{AtomicI64, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use axum::Json;
use base64::Engine as _;
use serde::Serialize;
use sha2::{Digest, Sha256};
use tracing::{debug, info, warn};
use wtransport::endpoint::IncomingSession;
use wtransport::{Endpoint, Identity, ServerConfig};

use crate::state::AppState;
use crate::utils::clock;
use crate::video::codec::registry::VideoEncoderType;

static CERT_HASH_B64: OnceLock<String> = OnceLock::new();
static TOKENS: OnceLock<Mutex<HashMap<String, Instant>>> = OnceLock::new();
static SPAWNED: OnceLock<()> = OnceLock::new();
static SESSION_COUNTER: AtomicU64 = AtomicU64::new(0);

const TOKEN_TTL: Duration = Duration::from_secs(120);
const FRAGMENT_SIZE: usize = 1100;
const VIDEO_HEADER: usize = 21;
const AUDIO_HEADER: usize = 16;
const MSG_VIDEO: u8 = 0;
const MSG_AUDIO: u8 = 1;
const MSG_CONTROL: u8 = 2;

fn tokens() -> &'static Mutex<HashMap<String, Instant>> {
    TOKENS.get_or_init(|| Mutex::new(HashMap::new()))
}

fn issue_token() -> String {
    let token = uuid::Uuid::new_v4().to_string();
    let mut map = tokens().lock().unwrap_or_else(|e| e.into_inner());
    map.retain(|_, expires| *expires > Instant::now());
    map.insert(token.clone(), Instant::now() + TOKEN_TTL);
    token
}

fn consume_token(token: &str) -> bool {
    let mut map = tokens().lock().unwrap_or_else(|e| e.into_inner());
    matches!(map.remove(token), Some(expires) if expires > Instant::now())
}

fn wt_port() -> u16 {
    std::env::var("ONE_KVM_WT_PORT")
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(443)
}

#[derive(Serialize)]
pub struct WtCertHashResponse {
    pub hash: String,
    pub port: u16,
}

pub async fn wt_cert_hash() -> Json<WtCertHashResponse> {
    Json(WtCertHashResponse {
        hash: CERT_HASH_B64.get().cloned().unwrap_or_default(),
        port: wt_port(),
    })
}

#[derive(Serialize)]
pub struct WtTokenResponse {
    pub token: String,
    pub port: u16,
}

pub async fn wt_token() -> Json<WtTokenResponse> {
    Json(WtTokenResponse {
        token: issue_token(),
        port: wt_port(),
    })
}

pub fn spawn(state: Arc<AppState>) {
    if SPAWNED.set(()).is_err() {
        return;
    }

    let identity = match Identity::self_signed(["localhost", "127.0.0.1", "::1"]) {
        Ok(identity) => identity,
        Err(error) => {
            warn!("webtransport: self-signed identity failed: {error}");
            return;
        }
    };

    let cert_der = identity.certificate_chain().as_slice()[0].der().to_vec();
    let digest = Sha256::digest(&cert_der);
    let _ = CERT_HASH_B64.set(base64::engine::general_purpose::STANDARD.encode(digest));

    let port = wt_port();
    let server_identity = identity.clone_identity();
    tokio::spawn(async move {
        let config = ServerConfig::builder()
            .with_bind_default(port)
            .with_identity(server_identity)
            .keep_alive_interval(Some(Duration::from_secs(3)))
            .build();

        let server = match Endpoint::server(config) {
            Ok(server) => server,
            Err(error) => {
                warn!("webtransport: bind udp :{port} failed: {error}");
                return;
            }
        };
        info!("webtransport: listening on udp :{port}");

        loop {
            let incoming = server.accept().await;
            tokio::spawn(handle_connection(incoming, state.clone()));
        }
    });
}

fn video_header(seq: u32, index: u16, total: u16, key: bool, pts_us: i64) -> Vec<u8> {
    let mut buffer = Vec::with_capacity(VIDEO_HEADER);
    buffer.push(MSG_VIDEO);
    buffer.extend_from_slice(&seq.to_be_bytes());
    buffer.extend_from_slice(&index.to_be_bytes());
    buffer.extend_from_slice(&total.to_be_bytes());
    buffer.push(if key { 1 } else { 0 });
    buffer.extend_from_slice(&[0u8; 3]);
    buffer.extend_from_slice(&pts_us.to_be_bytes());
    buffer
}

fn audio_packet(seq: u64, pts_us: i64, duration_ms: u32, data: &[u8]) -> Vec<u8> {
    let mut buffer = Vec::with_capacity(AUDIO_HEADER + data.len());
    buffer.push(MSG_AUDIO);
    buffer.extend_from_slice(&(seq as u32).to_be_bytes());
    buffer.extend_from_slice(&pts_us.to_be_bytes());
    buffer.extend_from_slice(&(duration_ms as u16).to_be_bytes());
    buffer.push(0);
    buffer.extend_from_slice(data);
    buffer
}

async fn handle_connection(incoming: IncomingSession, state: Arc<AppState>) {
    let request = match incoming.await {
        Ok(request) => request,
        Err(error) => {
            debug!("webtransport: incoming session failed: {error}");
            return;
        }
    };
    let path = request.path().to_string();
    if !path.is_empty() && path != "/video" {
        return;
    }

    let connection = match request.accept().await {
        Ok(connection) => connection,
        Err(error) => {
            debug!("webtransport: accept failed: {error}");
            return;
        }
    };

    // 第一条 datagram 必须是 token
    let token = match tokio::time::timeout(Duration::from_secs(5), connection.receive_datagram()).await
    {
        Ok(Ok(datagram)) => String::from_utf8_lossy(&datagram.payload()).trim().to_string(),
        _ => return,
    };
    if !consume_token(&token) {
        debug!("webtransport: invalid token");
        return;
    }

    let Some(mut frames) = state.stream_manager.subscribe_encoded_frames().await else {
        return;
    };
    let mut audio_rx = state.audio.subscribe_opus().await;
    let mut video_origin_us = state.stream_manager.video_start_abs_us().await.unwrap_or(0);
    let _ = state.stream_manager.request_keyframe().await;

    let session_id = SESSION_COUNTER.fetch_add(1, Ordering::Relaxed);
    info!(
        "webtransport: session {session_id} streaming (audio={})",
        audio_rx.is_some()
    );

    let fallback_origin = AtomicI64::new(0);

    loop {
        tokio::select! {
            datagram = connection.receive_datagram() => {
                match datagram {
                    Ok(datagram) => {
                        let payload = datagram.payload();
                        if payload.first() == Some(&b'K') {
                            let _ = state.stream_manager.request_keyframe().await;
                            continue;
                        }
                        if payload.first() == Some(&MSG_CONTROL) {
                            let text = String::from_utf8_lossy(&payload[1..]);
                            let is_keyframe = text.contains("keyframe") || text.contains("\"k\"");
                            if is_keyframe {
                                let _ = state.stream_manager.request_keyframe().await;
                            }
                        }
                    }
                    Err(_) => break,
                }
            }
            frame = frames.recv() => {
                let Some(frame) = frame else { break };
                if !matches!(frame.codec, VideoEncoderType::H264) {
                    continue;
                }

                let data = &frame.data;
                let total = data.len().div_ceil(FRAGMENT_SIZE);
                if total == 0 || total > u16::MAX as usize {
                    continue;
                }
                let key = frame.is_keyframe;
                let seq = frame.sequence as u32;

                let origin = if video_origin_us > 0 {
                    video_origin_us
                } else {
                    let cached = fallback_origin.load(Ordering::Relaxed);
                    if cached > 0 {
                        cached
                    } else {
                        let anchor = clock::elapsed_us() - frame.pts_ms.saturating_mul(1000);
                        fallback_origin.store(anchor, Ordering::Relaxed);
                        video_origin_us = anchor;
                        anchor
                    }
                };
                let pts_us = origin.saturating_add(frame.pts_ms.saturating_mul(1000));

                let mut ok = true;
                for index in 0..total {
                    let start = index * FRAGMENT_SIZE;
                    let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
                    let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us);
                    buffer.extend_from_slice(&data[start..end]);
                    if connection.send_datagram(buffer).is_err() {
                        ok = false;
                        break;
                    }
                }
                if !ok {
                    break;
                }
            }
            audio = async {
                match audio_rx.as_mut() {
                    Some(rx) => rx.recv().await,
                    None => std::future::pending::<Option<Arc<crate::audio::OpusFrame>>>().await,
                }
            } => {
                match audio {
                    Some(frame) => {
                        let packet = audio_packet(
                            frame.sequence,
                            frame.pts_us.max(0),
                            frame.duration_ms,
                            &frame.data,
                        );
                        let _ = connection.send_datagram(packet);
                    }
                    None => {
                        audio_rx = None;
                    }
                }
            }
        }
    }

    info!("webtransport: session {session_id} ended");
}
''', "MSG_AUDIO")

print("直连音视频同会话（阶段 1）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
