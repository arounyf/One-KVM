//! WebTransport(QUIC)直连 H.264
//!
//! 使用自签 ECDSA P-256 证书(2 周有效),浏览器通过 `serverCertificateHashes`
//! 校验证书哈希,不需要安装 CA。视频帧按 datagram 分片发送:
//!
//! ```text
//! Bytes 0-3:   帧序号(u32 大端)
//! Bytes 4-5:   分片序号(u16 大端)
//! Bytes 6-7:   分片总数(u16 大端)
//! Byte 8:      标志位(bit0 = 关键帧)
//! Bytes 9-11:  保留
//! Bytes 12-19: PTS(毫秒 i64 大端)
//! Bytes 20+:   Annex-B 数据分片
//! ```
//!
//! 认证:客户端在会话建立后先发一条 datagram,内容为 `/api/transport/wt-token`
//! 签发的短时 token。客户端发送 `"K"` 请求关键帧。

use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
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
use crate::video::codec::registry::VideoEncoderType;

static CERT_HASH_B64: OnceLock<String> = OnceLock::new();
static TOKENS: OnceLock<Mutex<HashMap<String, Instant>>> = OnceLock::new();
static SPAWNED: OnceLock<()> = OnceLock::new();
static SESSION_COUNTER: AtomicU64 = AtomicU64::new(0);

const TOKEN_TTL: Duration = Duration::from_secs(120);
const FRAGMENT_SIZE: usize = 1100;
const HEADER_SIZE: usize = 20;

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

/// 自签证书的 SHA-256(base64),供浏览器 `serverCertificateHashes` 使用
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

/// 签发一次性连接 token
pub async fn wt_token() -> Json<WtTokenResponse> {
    Json(WtTokenResponse {
        token: issue_token(),
        port: wt_port(),
    })
}

/// 启动 QUIC/WebTransport 端点(幂等)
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
    let _ = state.stream_manager.request_keyframe().await;

    let session_id = SESSION_COUNTER.fetch_add(1, Ordering::Relaxed);
    info!("webtransport: session {session_id} streaming");

    loop {
        tokio::select! {
            datagram = connection.receive_datagram() => {
                match datagram {
                    Ok(datagram) => {
                        if datagram.payload().first() == Some(&b'K') {
                            let _ = state.stream_manager.request_keyframe().await;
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
                let key = if frame.is_keyframe { 1u8 } else { 0 };
                let seq = frame.sequence as u32;

                let mut ok = true;
                for index in 0..total {
                    let start = index * FRAGMENT_SIZE;
                    let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
                    let mut buffer = Vec::with_capacity(HEADER_SIZE + end - start);
                    buffer.extend_from_slice(&seq.to_be_bytes());
                    buffer.extend_from_slice(&(index as u16).to_be_bytes());
                    buffer.extend_from_slice(&(total as u16).to_be_bytes());
                    buffer.push(key);
                    buffer.extend_from_slice(&[0u8; 3]);
                    buffer.extend_from_slice(&frame.pts_ms.to_be_bytes());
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
        }
    }

    info!("webtransport: session {session_id} ended");
}
