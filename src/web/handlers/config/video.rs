use axum::{extract::State, Json};
use std::sync::Arc;

use crate::config::VideoConfig;
use crate::error::Result;
use crate::runtime::{apply_video_config, try_apply_lock};
use crate::state::AppState;

use super::types::VideoConfigUpdate;

pub async fn get_video_config(State(state): State<Arc<AppState>>) -> Json<VideoConfig> {
    Json(state.config.get().video.clone())
}

pub async fn update_video_config(
    State(state): State<Arc<AppState>>,
    Json(mut req): Json<VideoConfigUpdate>,
) -> Result<Json<VideoConfig>> {
    let selected_path = req
        .device
        .clone()
        .or_else(|| state.config.get().video.device.clone());
    let devices = state
        .stream_manager
        .list_devices()
        .await
        .unwrap_or_default();
    let selected_device = selected_path.as_deref().and_then(|path| {
        devices
            .iter()
            .find(|device| device.path.to_string_lossy().as_ref() == path)
    });
    if selected_device.is_some_and(|device| {
        device.control_mode == crate::video::device::VideoControlMode::SourceFollowing
    }) {
        req.ignore_source_following_parameters();
    }
    if let Some(ref edid) = req.edid {
        crate::video::edid::normalize(edid)
            .map_err(|error| crate::error::AppError::BadRequest(format!("EDID: {error}")))?;
    }
    req.validate()?;

    let old_edid = state.config.get().video.edid.clone();

    let _apply_guard = try_apply_lock(&state.config_apply_locks.video, "video")?;

    state
        .config
        .update(|config| {
            req.apply_to(&mut config.video);
        })
        .await?;

    let new_video_config = state.config.get().video.clone();
    let loop_out_supported = crate::video::loopout::output_supported();
    crate::video::loopout::set_enabled(
        new_video_config.loop_out_enabled && loop_out_supported,
    );
    if new_video_config.edid != old_edid {
        let target = new_video_config
            .device
            .as_deref()
            .and_then(|path| {
                devices
                    .iter()
                    .find(|device| device.path.to_string_lossy().as_ref() == path)
            })
            .or(selected_device)
            .or_else(|| {
                devices.iter().find(|device| {
                    crate::video::edid::supported_for_device(
                        &device.path,
                        device.bridge_kind.as_deref(),
                    )
                })
            });
        if let Some(device) = target {
            if crate::video::edid::supported_for_device(&device.path, device.bridge_kind.as_deref())
            {
                if let Err(error) = crate::video::edid::apply_for_device(
                    &device.path,
                    device.bridge_kind.as_deref(),
                    &new_video_config.edid,
                ) {
                    tracing::warn!("edid: failed to apply: {}", error);
                }
            } else {
                tracing::warn!(
                    "edid: device {} ({}) does not support EDID switching",
                    device.path.display(),
                    device.bridge_kind.as_deref().unwrap_or("unknown")
                );
            }
        } else if crate::video::edid::rk628_available() {
            // 兼容无法枚举到设备列表、但存在 RK628 sysfs 的旧场景
            if let Err(error) = crate::video::edid::apply_for_device(
                std::path::Path::new("/dev/video0"),
                Some("rk628"),
                &new_video_config.edid,
            ) {
                tracing::warn!("edid: failed to apply (rk628 fallback): {}", error);
            }
        } else {
            tracing::warn!("edid: no EDID-capable video device found");
        }
    }
    if new_video_config.loop_out_enabled && loop_out_supported {
        if let Err(error) = state.stream_manager.start().await {
            tracing::warn!("loop-out: failed to start capture: {}", error);
        }
    }

    apply_video_config(&state, &new_video_config).await?;

    Ok(Json(new_video_config))
}
