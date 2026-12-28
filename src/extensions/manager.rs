use std::collections::HashMap;
use std::sync::Arc;

use tokio::sync::RwLock;

use super::types::*;
use crate::events::EventBus;

#[cfg(unix)]
pub const TTYD_SOCKET_PATH: &str = "/var/run/one-kvm/ttyd.sock";
#[cfg(windows)]
pub const TTYD_TCP_ADDR: &str = "127.0.0.1:7681";

/// Extension registry. The web terminal is now built into One-KVM (native PTY),
/// so there are no external extension processes to launch or monitor.
pub struct ExtensionManager {
    availability: HashMap<ExtensionId, bool>,
    _event_bus: RwLock<Option<Arc<EventBus>>>,
}

impl Default for ExtensionManager {
    fn default() -> Self {
        Self::new()
    }
}

impl ExtensionManager {
    pub fn new() -> Self {
        let availability = ExtensionId::all()
            .iter()
            .map(|id| (*id, id.compiled()))
            .collect();
        Self {
            availability,
            _event_bus: RwLock::new(None),
        }
    }

    pub async fn set_event_bus(&self, event_bus: Arc<EventBus>) {
        *self._event_bus.write().await = Some(event_bus);
    }

    pub fn check_available(&self, id: ExtensionId) -> bool {
        *self.availability.get(&id).unwrap_or(&false)
    }

    pub async fn status(&self, id: ExtensionId) -> ExtensionStatus {
        if !self.check_available(id) {
            ExtensionStatus::Unavailable
        } else {
            ExtensionStatus::Stopped
        }
    }

    pub async fn start(&self, id: ExtensionId, _config: &ExtensionsConfig) -> Result<(), String> {
        if !id.compiled() {
            return Err(format!("{id} is not compiled in"));
        }
        Ok(())
    }

    pub async fn stop(&self, _id: ExtensionId) -> Result<(), String> {
        Ok(())
    }

    pub async fn logs(&self, _id: ExtensionId, _lines: usize) -> Vec<String> {
        Vec::new()
    }

    pub async fn health_check(&self, _config: &ExtensionsConfig) {}

    pub async fn start_enabled(&self, _config: &ExtensionsConfig) {}

    pub async fn stop_all(&self) {}
}
