use async_trait::async_trait;
use std::fs::{File, OpenOptions};
use std::io::Write;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;
use tokio::time::sleep;
use tracing::{debug, info, warn};

use super::traits::AtxKeyBackend;
use super::types::{AtxKeyConfig, LCUS_RELAY_MAX_CHANNEL};
use super::{discover_usb_relay_hidraw_devices, is_auto_device, is_usb_relay_hidraw};
use crate::error::{AppError, Result};

const LCUS_RELAY_COMMAND_LEN: usize = 4;

struct OpenDevice {
    path: String,
    file: File,
}

pub struct HidrawLinuxRelayBackend {
    config: AtxKeyConfig,
    handle: Mutex<Option<OpenDevice>>,
    initialized: AtomicBool,
}

impl HidrawLinuxRelayBackend {
    pub fn new(config: AtxKeyConfig) -> Self {
        Self {
            config,
            handle: Mutex::new(None),
            initialized: AtomicBool::new(false),
        }
    }

    fn validate_config(&self) -> Result<()> {
        if self.config.pin == 0 {
            return Err(AppError::Config(
                "LCUS HID relay channel must be 1-based (>= 1)".to_string(),
            ));
        }
        if self.config.pin > LCUS_RELAY_MAX_CHANNEL as u32 {
            return Err(AppError::Config(format!(
                "LCUS HID relay channel must be <= {}",
                LCUS_RELAY_MAX_CHANNEL
            )));
        }
        Ok(())
    }

    /// Resolve the hidraw device path.
    ///
    /// When `auto` is configured — or when the configured path is missing or no
    /// longer points at an LCUS relay (e.g. after the relay was moved to another
    /// USB port) — scan `/sys/class/hidraw` for the relay instead.
    fn resolve_device_path(configured: &str) -> Result<String> {
        let trimmed = configured.trim();
        if !is_auto_device(trimmed) && !trimmed.is_empty() && Path::new(trimmed).exists() {
            let name = Path::new(trimmed)
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or_default();
            if is_usb_relay_hidraw(name) {
                return Ok(trimmed.to_string());
            }
            warn!(
                "Configured LCUS HID relay device {} is not an LCUS relay, auto-detecting",
                trimmed
            );
        }

        let discovered = discover_usb_relay_hidraw_devices();
        if let Some(path) = discovered.first() {
            if !is_auto_device(trimmed) && !trimmed.is_empty() && path != trimmed {
                warn!(
                    "Configured LCUS HID relay device {} unavailable, auto-detected {}",
                    trimmed, path
                );
            }
            return Ok(path.clone());
        }

        Err(AppError::Internal(format!(
            "LCUS HID relay device not found (configured: {})",
            configured
        )))
    }

    fn open_device(&self) -> Result<OpenDevice> {
        let path = Self::resolve_device_path(&self.config.device)?;
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .open(&path)
            .map_err(|e| {
                AppError::Internal(format!(
                    "LCUS HID relay device open failed ({}): {}",
                    path, e
                ))
            })?;
        Ok(OpenDevice { path, file })
    }

    fn channel(&self) -> Result<u8> {
        let channel = u8::try_from(self.config.pin).map_err(|_| {
            AppError::Config(format!(
                "LCUS HID relay channel {} exceeds max {}",
                self.config.pin, LCUS_RELAY_MAX_CHANNEL
            ))
        })?;
        if channel == 0 {
            return Err(AppError::Config(
                "LCUS HID relay channel must be 1-based (>= 1)".to_string(),
            ));
        }
        if channel > LCUS_RELAY_MAX_CHANNEL {
            return Err(AppError::Config(format!(
                "LCUS HID relay channel must be <= {}",
                LCUS_RELAY_MAX_CHANNEL
            )));
        }
        Ok(channel)
    }

    fn write_to_device(device: &mut OpenDevice, cmd: &[u8]) -> std::io::Result<()> {
        device.file.write_all(cmd)?;
        device.file.flush()
    }

    fn send_command(&self, on: bool) -> Result<()> {
        let channel = self.channel()?;
        let cmd = Self::build_command(channel, on);
        let mut guard = self.handle.lock().unwrap();

        let first_error = match guard.as_mut() {
            Some(device) => match Self::write_to_device(device, &cmd) {
                Ok(()) => return Ok(()),
                Err(e) => e,
            },
            None => {
                return Err(AppError::Internal(
                    "LCUS HID relay not initialized".to_string(),
                ))
            }
        };

        // The relay may have been unplugged/replugged and got a new hidraw path.
        // Drop the stale handle, re-detect the device, and retry once.
        warn!(
            "LCUS HID relay write failed on {}, re-detecting device: {}",
            guard.as_ref().map(|d| d.path.as_str()).unwrap_or("?"),
            first_error
        );
        *guard = None;

        let mut device = self.open_device().map_err(|e| {
            AppError::Internal(format!(
                "LCUS HID relay write failed: {}; reconnect failed: {}",
                first_error, e
            ))
        })?;
        Self::write_to_device(&mut device, &cmd).map_err(|e| {
            AppError::Internal(format!(
                "LCUS HID relay write failed after reconnect to {}: {}",
                device.path, e
            ))
        })?;
        info!("LCUS HID relay reconnected on {}", device.path);
        *guard = Some(device);
        Ok(())
    }

    pub fn build_command(channel: u8, on: bool) -> [u8; LCUS_RELAY_COMMAND_LEN] {
        let state = if on { 1 } else { 0 };
        let checksum = 0xA0u8.wrapping_add(channel).wrapping_add(state);
        [0xA0, channel, state, checksum]
    }
}

#[async_trait]
impl AtxKeyBackend for HidrawLinuxRelayBackend {
    async fn init(&mut self) -> Result<()> {
        self.validate_config()?;

        info!(
            "Initializing LCUS HID relay ATX backend on {} channel {}",
            self.config.device, self.config.pin
        );

        let device = self.open_device()?;
        let path = device.path.clone();
        *self.handle.lock().unwrap() = Some(device);
        self.send_command(false)?;
        self.initialized.store(true, Ordering::Relaxed);

        debug!(
            "LCUS HID relay channel {} configured successfully on {}",
            self.config.pin, path
        );
        Ok(())
    }

    async fn pulse(&self, duration: Duration) -> Result<()> {
        if !self.is_initialized() {
            return Err(AppError::Internal(
                "LCUS HID relay not initialized".to_string(),
            ));
        }

        self.send_command(true)?;
        sleep(duration).await;
        self.send_command(false)?;
        Ok(())
    }

    async fn shutdown(&mut self) -> Result<()> {
        if self.is_initialized() {
            let _ = self.send_command(false);
        }
        *self.handle.lock().unwrap() = None;
        self.initialized.store(false, Ordering::Relaxed);
        Ok(())
    }

    fn is_initialized(&self) -> bool {
        self.initialized.load(Ordering::Relaxed)
    }
}

impl Drop for HidrawLinuxRelayBackend {
    fn drop(&mut self) {
        if self.is_initialized() {
            let _ = self.send_command(false);
        }
        *self.handle.lock().unwrap() = None;
    }
}

#[cfg(test)]
mod tests {
    use super::HidrawLinuxRelayBackend;

    #[test]
    fn lcus_hid_relay_command_format() {
        assert_eq!(
            HidrawLinuxRelayBackend::build_command(1, true),
            [0xA0, 0x01, 0x01, 0xA2]
        );
        assert_eq!(
            HidrawLinuxRelayBackend::build_command(1, false),
            [0xA0, 0x01, 0x00, 0xA1]
        );
    }
}
