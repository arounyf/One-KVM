use axum::{
    extract::{Path, Query, State},
    Json,
};
use serde::Deserialize;
use std::sync::Arc;
use typeshare::typeshare;

use crate::error::{AppError, Result};
use crate::extensions::{
    validate_extension_config, AirferryConfig, AirferryInfo, ExtensionId, ExtensionInfo,
    ExtensionLogs, ExtensionsStatus, TtydConfig, TtydInfo,
};
use crate::state::AppState;

fn bad_request(validation: std::result::Result<(), String>) -> Result<()> {
    validation.map_err(AppError::BadRequest)
}

pub async fn list_extensions(State(state): State<Arc<AppState>>) -> Json<ExtensionsStatus> {
    let config = state.config.get();
    let mgr = &state.extensions;

    let _ = mgr;
    let ttyd_available = cfg!(feature = "terminal");
    let ttyd_status = if !ttyd_available {
        crate::extensions::ExtensionStatus::Unavailable
    } else if config.extensions.ttyd.enabled {
        crate::extensions::ExtensionStatus::Running {
            pid: std::process::id(),
        }
    } else {
        crate::extensions::ExtensionStatus::Stopped
    };
    Json(ExtensionsStatus {
        ttyd: TtydInfo {
            available: ttyd_available,
            status: ttyd_status,
            config: config.extensions.ttyd.clone(),
        },
        airferry: AirferryInfo {
            available: cfg!(feature = "airferry"),
            config: config.extensions.airferry.clone(),
        },
    })
}

pub async fn get_extension(
    State(state): State<Arc<AppState>>,
    Path(id): Path<String>,
) -> Result<Json<ExtensionInfo>> {
    let ext_id: ExtensionId = id
        .parse()
        .map_err(|_| AppError::NotFound(format!("Unknown extension: {}", id)))?;

    let mgr = &state.extensions;

    Ok(Json(ExtensionInfo {
        available: mgr.check_available(ext_id),
        status: mgr.status(ext_id).await,
    }))
}

pub async fn start_extension(
    State(state): State<Arc<AppState>>,
    Path(id): Path<String>,
) -> Result<Json<ExtensionInfo>> {
    let ext_id: ExtensionId = id
        .parse()
        .map_err(|_| AppError::NotFound(format!("Unknown extension: {}", id)))?;

    let config = state.config.get();
    let mgr = &state.extensions;

    bad_request(validate_extension_config(ext_id, &config.extensions))?;

    mgr.start(ext_id, &config.extensions)
        .await
        .map_err(AppError::Internal)?;

    Ok(Json(ExtensionInfo {
        available: mgr.check_available(ext_id),
        status: mgr.status(ext_id).await,
    }))
}

pub async fn stop_extension(
    State(state): State<Arc<AppState>>,
    Path(id): Path<String>,
) -> Result<Json<ExtensionInfo>> {
    let ext_id: ExtensionId = id
        .parse()
        .map_err(|_| AppError::NotFound(format!("Unknown extension: {}", id)))?;

    let mgr = &state.extensions;

    mgr.stop(ext_id).await.map_err(AppError::Internal)?;

    Ok(Json(ExtensionInfo {
        available: mgr.check_available(ext_id),
        status: mgr.status(ext_id).await,
    }))
}

#[derive(Deserialize, Default)]
pub struct LogsQuery {
    /// Number of lines to return (default: 100, max: 500)
    pub lines: Option<usize>,
}

pub async fn get_extension_logs(
    State(state): State<Arc<AppState>>,
    Path(id): Path<String>,
    Query(params): Query<LogsQuery>,
) -> Result<Json<ExtensionLogs>> {
    let ext_id: ExtensionId = id
        .parse()
        .map_err(|_| AppError::NotFound(format!("Unknown extension: {}", id)))?;

    let lines = params.lines.unwrap_or(100).min(500);
    let logs = state.extensions.logs(ext_id, lines).await;

    Ok(Json(ExtensionLogs { id: ext_id, logs }))
}

#[typeshare]
#[derive(Debug, Deserialize)]
pub struct TtydConfigUpdate {
    pub enabled: Option<bool>,
    pub use_tmux: Option<bool>,
}

#[typeshare]
#[derive(Debug, Deserialize)]
pub struct AirferryConfigUpdate {
    pub enabled: Option<bool>,
}

#[cfg(feature = "airferry")]
pub async fn update_airferry_config(
    State(state): State<Arc<AppState>>,
    Json(req): Json<AirferryConfigUpdate>,
) -> Result<Json<AirferryConfig>> {
    state
        .config
        .update(|config| {
            if let Some(enabled) = req.enabled {
                config.extensions.airferry.enabled = enabled;
            }
        })
        .await?;
    let new_config = state.config.get();
    if !new_config.extensions.airferry.enabled {
        state.airferry.stop().await.ok();
    }
    Ok(Json(new_config.extensions.airferry.clone()))
}

#[cfg(feature = "terminal")]
pub async fn update_ttyd_config(
    State(state): State<Arc<AppState>>,
    Json(req): Json<TtydConfigUpdate>,
) -> Result<Json<TtydConfig>> {
    let current = state.config.get();
    let previous_shell = current.extensions.ttyd.shell.clone();

    state
        .config
        .update(|config| {
            let ttyd = &mut config.extensions.ttyd;
            if let Some(enabled) = req.enabled {
                ttyd.enabled = enabled;
            }
            if let Some(use_tmux) = req.use_tmux {
                ttyd.use_tmux = use_tmux;
            }
        })
        .await?;

    let new_config = state.config.get();
    let ttyd = &new_config.extensions.ttyd;
    if !ttyd.enabled || !ttyd.use_tmux || ttyd.shell != previous_shell {
        super::terminal::reset_persistent_terminal();
    }
    state.publish_device_info().await;
    Ok(Json(new_config.extensions.ttyd.clone()))
}
