use async_trait::async_trait;
use std::io::Write;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tokio::time::sleep;
use tracing::{debug, info, warn};

use super::is_auto_device;
use super::traits::{validate_serial_config, AtxKeyBackend, SharedSerialHandle};
use super::types::{AtxKeyConfig, LCUS_RELAY_MAX_CHANNEL};
use crate::error::{AppError, Result};

pub struct SerialRelayBackend {
    config: AtxKeyConfig,
    serial_handle: Mutex<Option<SharedSerialHandle>>,
    initialized: AtomicBool,
}

impl SerialRelayBackend {
    pub fn new(config: AtxKeyConfig) -> Self {
        Self {
            config,
            serial_handle: Mutex::new(None),
            initialized: AtomicBool::new(false),
        }
    }

    pub fn new_with_shared_serial(config: AtxKeyConfig, serial_handle: SharedSerialHandle) -> Self {
        Self {
            config,
            serial_handle: Mutex::new(Some(serial_handle)),
            initialized: AtomicBool::new(false),
        }
    }

    /// Resolve the serial device path.
    ///
    /// With `auto` configured (or when the configured path no longer exists, e.g.
    /// after the USB relay was moved to another port), pick the first available
    /// USB serial port.
    pub fn resolve_serial_device(configured: &str) -> Result<String> {
        let trimmed = configured.trim();
        if !is_auto_device(trimmed) && !trimmed.is_empty() && Path::new(trimmed).exists() {
            return Ok(trimmed.to_string());
        }

        if !is_auto_device(trimmed) && !trimmed.is_empty() {
            warn!(
                "Configured LCUS serial relay device {} unavailable, auto-detecting",
                trimmed
            );
        }

        let mut candidates: Vec<String> = Vec::new();
        if let Ok(entries) = std::fs::read_dir("/dev") {
            for entry in entries.flatten() {
                let name = entry.file_name();
                let name_str = name.to_string_lossy();
                if name_str.starts_with("ttyUSB") || name_str.starts_with("ttyACM") {
                    candidates.push(format!("/dev/{}", name_str));
                }
            }
        }
        if candidates.is_empty() {
            candidates = crate::utils::list_serial_ports()
                .into_iter()
                .filter(|p| p.starts_with("/dev/ttyUSB") || p.starts_with("/dev/ttyACM"))
                .collect();
        }
        candidates.sort();

        candidates.first().cloned().ok_or_else(|| {
            AppError::Internal(format!(
                "LCUS serial relay device not found (configured: {})",
                configured
            ))
        })
    }

    fn open_port(device: &str, baud_rate: u32) -> Result<Box<dyn serialport::SerialPort>> {
        serialport::new(device, baud_rate)
            .timeout(Duration::from_millis(100))
            .open()
            .map_err(|e| AppError::Internal(format!("Serial port open failed ({}): {}", device, e)))
    }

    pub fn open_shared_serial(device: &str, baud_rate: u32) -> Result<SharedSerialHandle> {
        let resolved = Self::resolve_serial_device(device)?;
        let port = Self::open_port(&resolved, baud_rate)?;
        Ok(Arc::new(Mutex::new(port)))
    }

    fn send_command(&self, on: bool) -> Result<()> {
        let channel = u8::try_from(self.config.pin).map_err(|_| {
            AppError::Config(format!(
                "LCUS serial relay channel {} exceeds max {}",
                self.config.pin, LCUS_RELAY_MAX_CHANNEL
            ))
        })?;
        if channel == 0 {
            return Err(AppError::Config(
                "LCUS serial relay channel must be 1-based (>= 1)".to_string(),
            ));
        }
        if channel > LCUS_RELAY_MAX_CHANNEL {
            return Err(AppError::Config(format!(
                "LCUS serial relay channel must be <= {}",
                LCUS_RELAY_MAX_CHANNEL
            )));
        }

        let cmd = Self::build_command(channel, on);

        let serial_handle = self
            .serial_handle
            .lock()
            .unwrap()
            .as_ref()
            .cloned()
            .ok_or_else(|| AppError::Internal("LCUS serial relay not initialized".to_string()))?;
        let mut port = serial_handle.lock().unwrap();

        if let Err(e) = port.write_all(&cmd).and_then(|_| port.flush()) {
            warn!(
                "LCUS serial relay write failed on {}, re-detecting device: {}",
                self.config.device, e
            );
        } else {
            return Ok(());
        }

        // The relay may have been unplugged/replugged and got a new tty path.
        // Re-detect the device, replace the port in place (shared by all
        // executors), and retry once.
        let path = Self::resolve_serial_device(&self.config.device)?;
        let new_port = Self::open_port(&path, self.config.baud_rate)?;
        *port = new_port;
        port.write_all(&cmd)
            .and_then(|_| port.flush())
            .map_err(|e| {
                AppError::Internal(format!(
                    "LCUS serial relay write failed after reconnect to {}: {}",
                    path, e
                ))
            })?;
        info!("LCUS serial relay reconnected on {}", path);

        Ok(())
    }

    pub fn build_command(channel: u8, on: bool) -> [u8; 4] {
        let state = if on { 1 } else { 0 };
        let checksum = 0xA0u8.wrapping_add(channel).wrapping_add(state);
        [0xA0, channel, state, checksum]
    }
}

#[async_trait]
impl AtxKeyBackend for SerialRelayBackend {
    async fn init(&mut self) -> Result<()> {
        validate_serial_config(&self.config)?;

        info!(
            "Initializing LCUS serial relay ATX backend on {} channel {}",
            self.config.device, self.config.pin
        );

        let existing_handle = self.serial_handle.lock().unwrap().as_ref().cloned();
        if existing_handle.is_none() {
            let shared = Self::open_shared_serial(&self.config.device, self.config.baud_rate)?;
            *self.serial_handle.lock().unwrap() = Some(shared);
        }

        self.send_command(false)?;
        self.initialized.store(true, Ordering::Relaxed);

        debug!(
            "LCUS serial relay channel {} configured successfully",
            self.config.pin
        );
        Ok(())
    }

    async fn pulse(&self, duration: Duration) -> Result<()> {
        if !self.is_initialized() {
            return Err(AppError::Internal(
                "LCUS serial relay not initialized".to_string(),
            ));
        }

        info!(
            "Pulse LCUS serial relay on {} channel {}",
            self.config.device, self.config.pin
        );
        self.send_command(true)?;
        sleep(duration).await;
        self.send_command(false)?;
        Ok(())
    }

    async fn shutdown(&mut self) -> Result<()> {
        if !self.is_initialized() {
            return Ok(());
        }

        let _ = self.send_command(false);
        *self.serial_handle.lock().unwrap() = None;
        self.initialized.store(false, Ordering::Relaxed);
        Ok(())
    }

    fn is_initialized(&self) -> bool {
        self.initialized.load(Ordering::Relaxed)
    }
}

#[cfg(test)]
mod tests {
    use super::SerialRelayBackend;

    #[test]
    fn lcus_serial_relay_command_format() {
        assert_eq!(
            SerialRelayBackend::build_command(1, true),
            [0xA0, 0x01, 0x01, 0xA2]
        );
        assert_eq!(
            SerialRelayBackend::build_command(1, false),
            [0xA0, 0x01, 0x00, 0xA1]
        );
    }
}

impl Drop for SerialRelayBackend {
    fn drop(&mut self) {
        if self.is_initialized() {
            let _ = self.send_command(false);
        }
        *self.serial_handle.lock().unwrap() = None;
    }
}
