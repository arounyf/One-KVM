//! WebTransport(QUIC) 直连 H.264 + Opus（音视频同一会话）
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

use std::collections::{HashMap, VecDeque};
use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU32, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use axum::Json;
use base64::Engine as _;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use tokio::sync::mpsc;
use tracing::{debug, info, warn};
use wtransport::endpoint::IncomingSession;
use wtransport::{Endpoint, Identity, ServerConfig};

use crate::state::AppState;
use crate::utils::clock;
use crate::video::codec::registry::VideoEncoderType;
use crate::video::pipeline::EncodedVideoFrame;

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
const MSG_KEYFRAME: u8 = 3;
const MSG_FEC: u8 = 4;
const FEC_BLOCK: usize = 4;
const MAX_RETAINED_FRAMES: usize = 16;
const PACE_TICK_MS: u64 = 2;
const PACE_OVERHEAD: f64 = 1.25;
const PACE_BUDGET_CAP: f64 = 16384.0;
const PACE_QUEUE_LIMIT: usize = 4096;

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

fn video_header(
    seq: u32,
    index: u16,
    total: u16,
    key: bool,
    pts_us: i64,
    frame_len: u32,
) -> Vec<u8> {
    let mut buffer = Vec::with_capacity(VIDEO_HEADER);
    buffer.push(MSG_VIDEO);
    buffer.extend_from_slice(&seq.to_be_bytes());
    buffer.extend_from_slice(&index.to_be_bytes());
    buffer.extend_from_slice(&total.to_be_bytes());
    buffer.push(if key { 1 } else { 0 });
    let len = frame_len & 0x00ff_ffff;
    buffer.extend_from_slice(&[(len >> 16) as u8, (len >> 8) as u8, len as u8]);
    buffer.extend_from_slice(&pts_us.to_be_bytes());
    buffer
}

#[derive(Deserialize)]
struct ControlMessage {
    #[serde(default)]
    t: String,
    #[serde(default)]
    seq: u32,
    #[serde(default)]
    idx: Vec<u16>,
    #[serde(default)]
    kbps: u32,
}

enum PaceItem {
    Back(Vec<u8>),
    Front(Vec<u8>),
}

async fn run_pacer(
    connection: wtransport::Connection,
    mut rx: mpsc::UnboundedReceiver<PaceItem>,
    kbps: Arc<AtomicU32>,
    pacing_active: Arc<AtomicBool>,
    last_nack_ms: Arc<AtomicU64>,
) {
    let mut ticker = tokio::time::interval(Duration::from_millis(PACE_TICK_MS));
    ticker.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
    let mut queue: VecDeque<Vec<u8>> = VecDeque::new();
    let mut budget = 0f64;

    loop {
        tokio::select! {
            item = rx.recv() => {
                match item {
                    Some(PaceItem::Back(buffer)) => queue.push_back(buffer),
                    Some(PaceItem::Front(buffer)) => queue.push_front(buffer),
                    None => break,
                }
                while queue.len() > PACE_QUEUE_LIMIT {
                    queue.pop_front();
                }
            }
            _ = ticker.tick() => {
                // 只有最近 5 秒发生过丢包才限速；否则直接排空（最低延迟）
                let active = pacing_active.load(Ordering::Relaxed)
                    && (crate::utils::clock::elapsed_ms()
                        - last_nack_ms.load(Ordering::Relaxed) as i64)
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
            }
        }
    }
}

fn video_fragment(
    seq: u32,
    index: usize,
    total: usize,
    key: bool,
    pts_us: i64,
    data: &[u8],
) -> Vec<u8> {
    let start = index * FRAGMENT_SIZE;
    let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
    let mut buffer = video_header(
        seq,
        index as u16,
        total as u16,
        key,
        pts_us,
        data.len() as u32,
    );
    buffer.extend_from_slice(&data[start..end]);
    buffer
}

fn fec_packet(
    seq: u32,
    block: usize,
    count: usize,
    total: usize,
    frame_len: u32,
    parity: &[u8],
) -> Vec<u8> {
    let mut buffer = Vec::with_capacity(14 + parity.len());
    buffer.push(MSG_FEC);
    buffer.extend_from_slice(&seq.to_be_bytes());
    buffer.extend_from_slice(&(block as u16).to_be_bytes());
    buffer.push(count as u8);
    buffer.extend_from_slice(&(total as u16).to_be_bytes());
    buffer.extend_from_slice(&frame_len.to_be_bytes());
    buffer.extend_from_slice(parity);
    buffer
}

fn enqueue_fec_blocks(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    data: &[u8],
    total: usize,
) {
    let frame_len = data.len() as u32;
    let mut block = 0usize;
    while block * FEC_BLOCK < total {
        let start_index = block * FEC_BLOCK;
        let count = FEC_BLOCK.min(total - start_index);
        let mut parity = vec![0u8; FRAGMENT_SIZE];
        for offset in 0..count {
            let index = start_index + offset;
            let start = index * FRAGMENT_SIZE;
            let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
            let chunk = &data[start..end];
            for (i, byte) in chunk.iter().enumerate() {
                parity[i] ^= byte;
            }
        }
        let buffer = fec_packet(seq, block, count, total, frame_len, &parity);
        let _ = tx.send(PaceItem::Back(buffer));
        block += 1;
    }
}

fn enqueue_video_fragments(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
    fec: bool,
) {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    if total == 0 || total > u16::MAX as usize {
        return;
    }
    for index in 0..total {
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Back(buffer.clone()));
        if duplicate {
            let _ = tx.send(PaceItem::Back(buffer));
        }
    }
    if fec && total > 3 {
        enqueue_fec_blocks(tx, seq, data, total);
    }
}

fn enqueue_retransmit(
    tx: &mpsc::UnboundedSender<PaceItem>,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    indexes: &[u16],
) {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    for &index in indexes {
        let index = index as usize;
        if index >= total {
            continue;
        }
        let buffer = video_fragment(seq, index, total, key, pts_us, data);
        let _ = tx.send(PaceItem::Front(buffer.clone()));
        // 重传双份
        let _ = tx.send(PaceItem::Front(buffer));
    }
}

fn send_video_fragments(
    connection: &wtransport::Connection,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    duplicate: bool,
) -> bool {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    if total == 0 || total > u16::MAX as usize {
        return true;
    }
    for index in 0..total {
        let start = index * FRAGMENT_SIZE;
        let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
        let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us, data.len() as u32);
        buffer.extend_from_slice(&data[start..end]);
        if connection.send_datagram(buffer.clone()).is_err() {
            return false;
        }
        if duplicate && connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
}

fn resend_video_fragments(
    connection: &wtransport::Connection,
    seq: u32,
    key: bool,
    pts_us: i64,
    data: &[u8],
    indexes: &[u16],
) -> bool {
    let total = data.len().div_ceil(FRAGMENT_SIZE);
    for &index in indexes {
        let index = index as usize;
        if index >= total {
            continue;
        }
        let start = index * FRAGMENT_SIZE;
        let end = ((index + 1) * FRAGMENT_SIZE).min(data.len());
        let mut buffer = video_header(seq, index as u16, total as u16, key, pts_us, data.len() as u32);
        buffer.extend_from_slice(&data[start..end]);
        if connection.send_datagram(buffer.clone()).is_err() {
            return false;
        }
        if connection.send_datagram(buffer).is_err() {
            return false;
        }
    }
    true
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

    // 告知客户端当前编码预设的码率上限（ABR 起点/上限）
    if let Some(max_kbps) = state.stream_manager.video_bitrate_kbps().await {
        let json = serde_json::json!({ "t": "maxbitrate", "kbps": max_kbps }).to_string();
        let mut buffer = vec![MSG_CONTROL];
        buffer.extend_from_slice(json.as_bytes());
        let _ = connection.send_datagram(buffer);
        info!("webtransport: session {session_id} max bitrate {max_kbps} kbps");
        // 新会话恢复编码码率到预设上限（ABR 下调会留在共享编码器上）
        if let Err(error) = state
            .stream_manager
            .set_video_bitrate_kbps(max_kbps)
            .await
        {
            debug!("webtransport: restore bitrate {max_kbps} failed: {error}");
        }
    } else {
        warn!("webtransport: session {session_id} has no bitrate config for ABR");
    }

    let fallback_origin = AtomicI64::new(0);
    // (seq, absolute pts_us, frame) 保留最近若干帧用于 NACK 重传
    let mut retained: VecDeque<(u32, i64, Arc<EncodedVideoFrame>)> = VecDeque::new();
    // 最近收到过 NACK：在这段时间内关键帧分片也发两份
    let mut lossy_until: Option<Instant> = None;
    let mut nack_count = 0u64;

    let initial_kbps = state
        .stream_manager
        .video_bitrate_kbps()
        .await
        .unwrap_or(4000)
        .max(300);
    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let mut last_max_kbps = initial_kbps;
    let mut bitrate_tick = tokio::time::interval(Duration::from_secs(1));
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
    }

    loop {
        tokio::select! {
            _ = bitrate_tick.tick() => {
                if let Some(max_kbps) = state.stream_manager.video_bitrate_kbps().await {
                    if max_kbps != last_max_kbps {
                        last_max_kbps = max_kbps;
                        let json = serde_json::json!({ "t": "maxbitrate", "kbps": max_kbps })
                            .to_string();
                        let mut buffer = vec![MSG_CONTROL];
                        buffer.extend_from_slice(json.as_bytes());
                        let _ = connection.send_datagram(buffer);
                        paced_kbps.store(max_kbps.max(300), Ordering::Relaxed);
                        if let Err(error) = state
                            .stream_manager
                            .set_video_bitrate_kbps(max_kbps)
                            .await
                        {
                            debug!(
                                "webtransport: apply preset max bitrate {max_kbps} failed: {error}"
                            );
                        }
                        info!("webtransport: preset max bitrate -> {max_kbps} kbps");
                    }
                }
            }
            datagram = connection.receive_datagram() => {
                match datagram {
                    Ok(datagram) => {
                        let payload = datagram.payload();
                        if payload.first() == Some(&b'K') {
                            let _ = state.stream_manager.request_keyframe().await;
                            continue;
                        }
                        if payload.first() == Some(&MSG_CONTROL) {
                            if let Ok(message) =
                                serde_json::from_slice::<ControlMessage>(&payload[1..])
                            {
                                match message.t.as_str() {
                                    "keyframe" | "k" => {
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }
                                    "bitrate" => {
                                        let kbps = message.kbps.clamp(256, 20000);
                                        info!("webtransport: ABR bitrate -> {kbps} kbps");
                                        paced_kbps.store(kbps, Ordering::Relaxed);
                                        if let Err(error) = state
                                            .stream_manager
                                            .set_video_bitrate_kbps(kbps)
                                            .await
                                        {
                                            debug!(
                                                "webtransport: set bitrate {kbps} failed: {error}"
                                            );
                                        }
                                    }
                                    "nack" => {
                                        nack_count += 1;
                                        lossy_until = Some(Instant::now() + Duration::from_secs(5));
                                        last_nack_ms.store(
                                            crate::utils::clock::elapsed_ms() as u64,
                                            Ordering::Relaxed,
                                        );
                                        // 不启用 pacing：实验台证明低于实际速率的 pacing 会积压
                                        pacing_active.store(false, Ordering::Relaxed);
                                        if let Some((_, pts_us, frame)) = retained
                                            .iter()
                                            .find(|(seq, _, _)| *seq == message.seq)
                                        {
                                            enqueue_retransmit(
                                                &pace_tx,
                                                message.seq,
                                                frame.is_keyframe,
                                                *pts_us,
                                                &frame.data,
                                                &message.idx,
                                            );
                                        }
                                    }
                                    _ => {}
                                }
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

                if key {
                    // 关键帧只走可靠流（pacing 下 datagram 突发会挤死 P 帧）
                    // 关键帧流写独立 task：丢包时 QUIC 流控会长时间 await，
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
                    continue;
                }
                enqueue_video_fragments(
                    &pace_tx,
                    seq,
                    key,
                    pts_us,
                    data,
                    false,
                    lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false),
                );
                retained.push_back((seq, pts_us, frame.clone()));
                while retained.len() > MAX_RETAINED_FRAMES {
                    retained.pop_front();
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
                        // 发三份，客户端按 seq 去重；20% 丢包下丢音频概率 0.8%
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet.clone());
                        let _ = connection.send_datagram(packet);
                    }
                    None => {
                        audio_rx = None;
                    }
                }
            }
        }
    }

    info!("webtransport: session {session_id} ended (nacks={nack_count})");
}
