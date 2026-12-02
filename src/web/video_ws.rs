//! H.264 直连 WebSocket
//!
//! 把共享编码管线产出的 H.264 Annex-B 帧直接通过 WebSocket 推给浏览器,
//! 由前端 WebCodecs `VideoDecoder` 解码。不经过 WebRTC/ICE/STUN/TURN。
//!
//! ## 二进制帧格式(服务端 -> 浏览器)
//!
//! ```text
//! Byte 0:      标志位(bit0 = 1 表示关键帧/IDR)
//! Bytes 1-8:   PTS(毫秒, i64 大端)
//! Bytes 9-16:  序号(u64 大端)
//! Bytes 17+:   Annex-B 码流(SPS/PPS/IDR/P...)
//! ```
//!
//! ## 浏览器 -> 服务端(文本 JSON)
//!
//! - `{"type":"keyframe"}` 请求一个 IDR(解码器初始化/丢帧恢复时用)

use axum::{
    extract::{
        ws::{Message, WebSocket, WebSocketUpgrade},
        State,
    },
    response::Response,
};
use futures::{SinkExt, StreamExt};
use std::sync::Arc;
use tracing::{debug, info, warn};

use crate::state::AppState;
use crate::video::codec::registry::VideoEncoderType;

const FLAG_KEYFRAME: u8 = 0x01;
const FRAME_HEADER_LEN: usize = 17;

pub async fn video_ws_handler(
    ws: WebSocketUpgrade,
    State(state): State<Arc<AppState>>,
) -> Response {
    ws.on_upgrade(move |socket| handle_video_socket(socket, state))
}

async fn handle_video_socket(mut socket: WebSocket, state: Arc<AppState>) {
    let Some(mut frames) = state.stream_manager.subscribe_encoded_frames().await else {
        warn!("h264 ws: encoded frame subscription unavailable");
        let _ = socket
            .send(Message::Text(
                "{\"type\":\"error\",\"message\":\"video pipeline unavailable\"}".into(),
            ))
            .await;
        let _ = socket.close().await;
        return;
    };

    if let Err(error) = state.stream_manager.request_keyframe().await {
        debug!("h264 ws: request_keyframe failed: {}", error);
    }
    info!("h264 ws: client subscribed");

    loop {
        tokio::select! {
            maybe_frame = frames.recv() => {
                let Some(frame) = maybe_frame else {
                    debug!("h264 ws: frame source closed");
                    break;
                };
                if !matches!(frame.codec, VideoEncoderType::H264) {
                    let _ = socket
                        .send(Message::Text(
                            "{\"type\":\"error\",\"message\":\"current codec is not H.264\"}".into(),
                        ))
                        .await;
                    break;
                }

                let mut buf = Vec::with_capacity(FRAME_HEADER_LEN + frame.data.len());
                buf.push(if frame.is_keyframe { FLAG_KEYFRAME } else { 0 });
                buf.extend_from_slice(&frame.pts_ms.to_be_bytes());
                buf.extend_from_slice(&frame.sequence.to_be_bytes());
                buf.extend_from_slice(&frame.data);

                if let Err(error) = socket.send(Message::Binary(buf.into())).await {
                    debug!("h264 ws: send failed: {}", error);
                    break;
                }
            }
            message = socket.recv() => {
                match message {
                    Some(Ok(Message::Text(text))) => {
                        if text.contains("keyframe") {
                            let _ = state.stream_manager.request_keyframe().await;
                        }
                    }
                    Some(Ok(Message::Close(_))) | None => break,
                    Some(Err(error)) => {
                        debug!("h264 ws: receive error: {}", error);
                        break;
                    }
                    _ => {}
                }
            }
        }
    }

    let _ = socket.close().await;
    info!("h264 ws: client disconnected");
}
