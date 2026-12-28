use std::sync::Arc;
use std::time::{Duration, Instant};

use tokio::sync::mpsc;
use tokio::task::JoinHandle;

use crate::config::ConfigStore;
use crate::events::EventBus;
use crate::extensions::ExtensionManager;
use crate::state::AppState;

pub(super) struct RuntimeSupervisor {
    tasks: Vec<JoinHandle<()>>,
}

impl RuntimeSupervisor {
    pub(super) fn start(
        state: Arc<AppState>,
        events: Arc<EventBus>,
        extensions: Arc<ExtensionManager>,
        config: ConfigStore,
    ) -> Self {
        let web_sessions = state.sessions.clone();
        let redfish_sessions = state.redfish_sessions.clone();
        let mut tasks = spawn_device_info_broadcaster(state.clone(), events);
        tasks.push(tokio::spawn(async move { web_sessions.reap().await }));
        tasks.push(tokio::spawn(async move { redfish_sessions.reap().await }));
        tasks.push(spawn_extension_health_check(extensions, config.clone()));
        tasks.push(spawn_video_device_watchdog(state.clone()));
        tasks.push(spawn_hid_recovery_watchdog(state, config));
        Self { tasks }
    }

    pub(super) async fn shutdown(&mut self, state: &Arc<AppState>) {
        for task in self.tasks.drain(..) {
            task.abort();
        }
        cleanup(state).await;
    }
}

fn spawn_extension_health_check(
    extensions: Arc<ExtensionManager>,
    config: ConfigStore,
) -> JoinHandle<()> {
    let task = tokio::spawn(async move {
        let mut interval = tokio::time::interval(Duration::from_secs(30));
        loop {
            interval.tick().await;
            let config = config.get();
            extensions.health_check(&config.extensions).await;
        }
    });
    tracing::info!("Extension health check task started");
    task
}

fn spawn_video_device_watchdog(state: Arc<AppState>) -> JoinHandle<()> {
    let task = tokio::spawn(async move {
        let mut interval = tokio::time::interval(Duration::from_secs(3));
        interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
        loop {
            interval.tick().await;
            if state.stream_manager.retry_missing_video_device().await {
                state.publish_device_info().await;
            }
        }
    });
    tracing::info!("Video device watchdog task started");
    task
}

fn spawn_device_info_broadcaster(
    state: Arc<AppState>,
    events: Arc<EventBus>,
) -> Vec<JoinHandle<()>> {
    enum DeviceInfoTrigger {
        Event,
        Lagged { topic: &'static str, count: u64 },
    }

    const DEVICE_INFO_TOPICS: &[&str] = &[
        "stream.state_changed",
        "stream.config_applied",
        "stream.mode_ready",
    ];
    const DEBOUNCE_MS: u64 = 100;

    let (trigger_tx, mut trigger_rx) = mpsc::unbounded_channel();
    let mut tasks = Vec::new();

    for topic in DEVICE_INFO_TOPICS {
        let Some(mut rx) = events.subscribe_topic(topic) else {
            tracing::warn!(
                "DeviceInfo broadcaster missing topic subscription: {}",
                topic
            );
            continue;
        };

        let trigger_tx = trigger_tx.clone();
        let topic_name = *topic;
        tasks.push(tokio::spawn(async move {
            loop {
                match rx.recv().await {
                    Ok(_) => {
                        if trigger_tx.send(DeviceInfoTrigger::Event).is_err() {
                            break;
                        }
                    }
                    Err(tokio::sync::broadcast::error::RecvError::Lagged(count)) => {
                        if trigger_tx
                            .send(DeviceInfoTrigger::Lagged {
                                topic: topic_name,
                                count,
                            })
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(tokio::sync::broadcast::error::RecvError::Closed) => break,
                }
            }
        }));
    }

    {
        let mut dirty_rx = events.subscribe_device_info_dirty();
        let trigger_tx = trigger_tx.clone();
        tasks.push(tokio::spawn(async move {
            loop {
                match dirty_rx.recv().await {
                    Ok(()) => {
                        if trigger_tx.send(DeviceInfoTrigger::Event).is_err() {
                            break;
                        }
                    }
                    Err(tokio::sync::broadcast::error::RecvError::Lagged(count)) => {
                        if trigger_tx
                            .send(DeviceInfoTrigger::Lagged {
                                topic: "device_info_dirty",
                                count,
                            })
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(tokio::sync::broadcast::error::RecvError::Closed) => break,
                }
            }
        }));
    }

    tasks.push(tokio::spawn(async move {
        let mut last_broadcast = Instant::now() - Duration::from_millis(DEBOUNCE_MS);
        let mut pending_broadcast = false;

        loop {
            let recv_result = if pending_broadcast {
                let remaining =
                    DEBOUNCE_MS.saturating_sub(last_broadcast.elapsed().as_millis() as u64);
                tokio::time::timeout(Duration::from_millis(remaining), trigger_rx.recv()).await
            } else {
                Ok(trigger_rx.recv().await)
            };

            match recv_result {
                Ok(Some(DeviceInfoTrigger::Event)) => {
                    pending_broadcast = true;
                }
                Ok(Some(DeviceInfoTrigger::Lagged { topic, count })) => {
                    tracing::warn!(
                        "DeviceInfo broadcaster lagged by {} events on topic {}",
                        count,
                        topic
                    );
                    pending_broadcast = true;
                }
                Ok(None) => {
                    tracing::info!("Event bus closed, stopping DeviceInfo broadcaster");
                    break;
                }
                Err(_timeout) => {}
            }

            if pending_broadcast && last_broadcast.elapsed() >= Duration::from_millis(DEBOUNCE_MS) {
                state.publish_device_info().await;
                tracing::trace!("Broadcasted DeviceInfo (debounced)");
                last_broadcast = Instant::now();
                pending_broadcast = false;
            }
        }
    }));

    tracing::info!(
        "DeviceInfo broadcaster task started (debounce: {}ms)",
        DEBOUNCE_MS
    );
    tasks
}

async fn cleanup(state: &Arc<AppState>) {
    #[cfg(feature = "airferry")]
    if let Err(error) = state.airferry.stop().await {
        tracing::warn!("Failed to stop AirFerry receiver: {}", error);
    }
    state.extensions.stop_all().await;
    tracing::info!("Extensions stopped");

    state.remote_access.shutdown().await;

    if let Err(error) = state.stream_manager.stop().await {
        tracing::warn!("Failed to stop streamer: {}", error);
    }

    if let Err(error) = state.hid.shutdown().await {
        tracing::warn!("Failed to shutdown HID: {}", error);
    }

    #[cfg(unix)]
    {
        let msd = state.msd.write().await.take();
        if let Some(msd) = msd {
            if let Err(error) = msd.shutdown().await {
                tracing::warn!("Failed to shutdown MSD: {}", error);
            }
        }

        if let Err(error) = state.otg_service.shutdown().await {
            tracing::warn!("Failed to shutdown OTG: {}", error);
        }
    }

    let atx = state.atx.write().await.take();
    if let Some(atx) = atx {
        if let Err(error) = atx.shutdown().await {
            tracing::warn!("Failed to shutdown ATX: {}", error);
        }
    }

    if let Err(error) = state.audio.shutdown().await {
        tracing::warn!("Failed to shutdown audio: {}", error);
    }

    if let Err(error) = state.watchdog.disable().await {
        tracing::error!(
            "CRITICAL: failed to disable hardware watchdog during shutdown: {}",
            error
        );
    }
}

/// HID ESHUTDOWN 自愈看门狗。
///
/// `/dev/hidg*` 的端点被内核 shutdown 之后，one-kvm 只会 reopen 文件句柄，
/// 端点状态没变，写还是 ESHUTDOWN —— 死循环且不会自愈（现场要人工重启服务）。
/// 这里检测到持续 ESHUTDOWN 就重建一次 gadget，把「人工重启」自动化。
fn spawn_hid_recovery_watchdog(state: Arc<AppState>, config: ConfigStore) -> JoinHandle<()> {
    use crate::hid::HidBackendType;

    // MSD 插拔时 eshutdown 会短暂出现，必须持续一段时间才认定为卡死。
    // 节点消失（enoent/enodev）阈值给大一点：用户改 HID 配置时 gadget 会重建，
    // 那期间节点本来就不存在。
    const STUCK_AFTER_ESHUTDOWN: Duration = Duration::from_secs(5);
    const STUCK_AFTER_MISSING: Duration = Duration::from_secs(15);
    const FIRST_BACKOFF: Duration = Duration::from_secs(10);
    const MAX_BACKOFF: Duration = Duration::from_secs(120);

    let task = tokio::spawn(async move {
        let mut tick = tokio::time::interval(Duration::from_secs(2));
        let mut stuck_since: Option<Instant> = None;
        let mut next_attempt = Instant::now();
        let mut backoff = FIRST_BACKOFF;

        loop {
            tick.tick().await;

            if !matches!(state.hid.backend_type().await, HidBackendType::Otg { .. }) {
                stuck_since = None;
                continue;
            }

            let snapshot = state.hid.snapshot().await;
            let error_code = snapshot.error_code.as_deref();
            let threshold = match error_code {
                // 端点被 shutdown：拔插、被控机重启、gadget 重建后最常见
                Some("eshutdown") => STUCK_AFTER_ESHUTDOWN,
                // /dev/hidg* 节点不见了
                Some("enoent") | Some("enodev") => STUCK_AFTER_MISSING,
                _ => {
                    stuck_since = None;
                    backoff = FIRST_BACKOFF;
                    continue;
                }
            };

            let since = *stuck_since.get_or_insert_with(Instant::now);
            if since.elapsed() < threshold || Instant::now() < next_attempt {
                continue;
            }

            tracing::warn!(
                "HID 卡在 {} {}s 无法自愈，自动重建 OTG gadget",
                error_code.unwrap_or("?"),
                since.elapsed().as_secs()
            );

            let cfg = config.get();
            match state.usb.force_otg_rebuild(&cfg).await {
                Ok(()) => tracing::info!("OTG gadget 已重建，HID 后端已重载"),
                Err(error) => tracing::warn!("自动重建 OTG gadget 失败: {error}"),
            }

            stuck_since = None;
            next_attempt = Instant::now() + backoff;
            backoff = std::cmp::min(backoff * 2, MAX_BACKOFF);
        }
    });
    tracing::info!("HID ESHUTDOWN recovery watchdog started");
    task
}
