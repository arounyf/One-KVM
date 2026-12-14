use super::{DeviceInfo, DiskSpaceInfo, NetworkAddress};
use crate::error::{AppError, Result};
use crate::utils::hostname_uname;

pub fn get_disk_space(path: &std::path::Path) -> Result<DiskSpaceInfo> {
    let stat = nix::sys::statvfs::statvfs(path)
        .map_err(|e| AppError::Internal(format!("Failed to get disk space: {}", e)))?;

    let block_size = stat.block_size() as u64;
    let total = stat.blocks() as u64 * block_size;
    let available = stat.blocks_available() as u64 * block_size;
    let used = total.saturating_sub(stat.blocks_free() as u64 * block_size);

    Ok(DiskSpaceInfo {
        total,
        available,
        used,
    })
}

pub fn get_device_info() -> DeviceInfo {
    let mem_info = get_meminfo();

    DeviceInfo {
        hostname: hostname_uname(),
        cpu_model: get_cpu_model(),
        cpu_usage: get_cpu_usage(),
        memory_total: mem_info.total,
        memory_used: mem_info.total.saturating_sub(mem_info.available),
        network_addresses: get_network_addresses(),
        serial_ports: crate::utils::list_serial_ports(),
    }
}

fn get_cpu_model() -> String {
    let cpuinfo = std::fs::read_to_string("/proc/cpuinfo").ok();
    let content = cpuinfo.as_deref().unwrap_or("");
    let cores = content
        .lines()
        .filter(|line| line.starts_with("processor"))
        .count()
        .max(1);

    if let Some(hardware) = cpuinfo_field(content, "Hardware") {
        return compose_cpu_model(hardware, cores, parse_arm_core(content));
    }

    if let Some(model) = parse_cpu_model_from_cpuinfo_content(Some(content)) {
        return model;
    }

    let soc = read_soc_from_compatible().unwrap_or_else(|| std::env::consts::ARCH.to_string());
    compose_cpu_model(&soc, cores, parse_arm_core(content))
}

fn compose_cpu_model(soc: &str, cores: usize, core: Option<&str>) -> String {
    match core {
        Some(core) => format!("{}（{}×{}）", soc, cores, core),
        None => soc.to_string(),
    }
}

fn cpuinfo_field<'a>(content: &'a str, key: &str) -> Option<&'a str> {
    content.lines().find_map(|line| {
        let (name, value) = line.split_once(':')?;
        if name.trim() != key {
            return None;
        }
        let value = value.trim();
        if value.is_empty() {
            None
        } else {
            Some(value)
        }
    })
}

fn parse_cpu_model_from_cpuinfo_content(content: Option<&str>) -> Option<String> {
    let content = content?;
    cpuinfo_field(content, "model name").map(|value| value.to_string())
}

fn parse_arm_core(content: &str) -> Option<&'static str> {
    let part = cpuinfo_field(content, "CPU part")?.to_ascii_lowercase();
    let core = match part.as_str() {
        "0xd03" => "Cortex-A53",
        "0xd04" => "Cortex-A35",
        "0xd05" => "Cortex-A55",
        "0xd07" => "Cortex-A57",
        "0xd08" => "Cortex-A72",
        "0xd09" => "Cortex-A73",
        "0xd0a" => "Cortex-A75",
        "0xd0b" => "Cortex-A76",
        "0xd0c" => "Neoverse-N1",
        "0xd0d" => "Cortex-A77",
        "0xd41" => "Cortex-A78",
        "0xd46" => "Cortex-A510",
        "0xd47" => "Cortex-A710",
        "0xd48" => "Cortex-X2",
        "0xd4d" => "Cortex-A715",
        "0xd4e" => "Cortex-X3",
        _ => return None,
    };
    Some(core)
}

fn read_soc_from_compatible() -> Option<String> {
    let bytes = std::fs::read("/proc/device-tree/compatible").ok()?;
    let text = String::from_utf8_lossy(&bytes);
    for entry in text.split('\0') {
        let entry = entry.trim();
        if entry.is_empty() {
            continue;
        }
        let Some((vendor, chip)) = entry.split_once(',') else {
            continue;
        };
        if vendor.is_empty() || chip.is_empty() || chip.contains('-') {
            continue;
        }
        let mut chars = vendor.chars();
        let first = chars.next()?;
        let vendor = format!(
            "{}{}",
            first.to_uppercase().collect::<String>(),
            chars.as_str()
        );
        return Some(format!("{} {}", vendor, chip.to_uppercase()));
    }
    None
}

#[cfg(test)]
fn read_device_tree_model() -> Option<String> {
    std::fs::read("/proc/device-tree/model")
        .ok()
        .and_then(|bytes| parse_device_tree_model_bytes(bytes.as_slice()))
}

#[cfg(test)]
fn parse_device_tree_model_bytes(bytes: &[u8]) -> Option<String> {
    let model = String::from_utf8_lossy(bytes)
        .trim_matches(|c: char| c == '\0' || c.is_whitespace())
        .to_string();

    if model.is_empty() {
        None
    } else {
        Some(model)
    }
}

static CPU_PREV_STATS: std::sync::OnceLock<std::sync::Mutex<(u64, u64)>> =
    std::sync::OnceLock::new();

fn get_cpu_usage() -> f32 {
    let content = match std::fs::read_to_string("/proc/stat") {
        Ok(c) => c,
        Err(_) => return 0.0,
    };

    let cpu_line = match content.lines().next() {
        Some(line) if line.starts_with("cpu ") => line,
        _ => return 0.0,
    };

    let parts: Vec<u64> = cpu_line
        .split_whitespace()
        .skip(1)
        .take(8)
        .filter_map(|s| s.parse().ok())
        .collect();

    if parts.len() < 4 {
        return 0.0;
    }

    let idle = parts[3] + parts.get(4).unwrap_or(&0);
    let total: u64 = parts.iter().sum();

    let prev_mutex = CPU_PREV_STATS.get_or_init(|| std::sync::Mutex::new((0, 0)));
    let mut prev = prev_mutex.lock().unwrap();
    let (prev_idle, prev_total) = *prev;

    let idle_delta = idle.saturating_sub(prev_idle);
    let total_delta = total.saturating_sub(prev_total);
    *prev = (idle, total);

    if total_delta == 0 {
        return 0.0;
    }

    let usage = 100.0 * (1.0 - (idle_delta as f64 / total_delta as f64));
    usage as f32
}

struct MemInfo {
    total: u64,
    available: u64,
}

fn get_meminfo() -> MemInfo {
    let content = match std::fs::read_to_string("/proc/meminfo") {
        Ok(c) => c,
        Err(_) => {
            return MemInfo {
                total: 0,
                available: 0,
            }
        }
    };

    let mut total = 0u64;
    let mut available = 0u64;

    for line in content.lines() {
        if line.starts_with("MemTotal:") {
            if let Some(kb) = line
                .split_whitespace()
                .nth(1)
                .and_then(|v| v.parse::<u64>().ok())
            {
                total = kb * 1024;
            }
        } else if line.starts_with("MemAvailable:") {
            if let Some(kb) = line
                .split_whitespace()
                .nth(1)
                .and_then(|v| v.parse::<u64>().ok())
            {
                available = kb * 1024;
            }
        }

        if total > 0 && available > 0 {
            break;
        }
    }

    MemInfo { total, available }
}

fn get_network_addresses() -> Vec<NetworkAddress> {
    get_network_addresses_ifaddrs()
}

fn get_network_addresses_ifaddrs() -> Vec<NetworkAddress> {
    let all_addrs = match nix::ifaddrs::getifaddrs() {
        Ok(addrs) => addrs,
        Err(_) => return Vec::new(),
    };

    let mut up_ifaces = std::collections::HashSet::new();
    let net_dir = match std::fs::read_dir("/sys/class/net") {
        Ok(dir) => dir,
        Err(_) => return Vec::new(),
    };

    for entry in net_dir.flatten() {
        let iface_name = match entry.file_name().into_string() {
            Ok(name) => name,
            Err(_) => continue,
        };

        if iface_name == "lo" {
            continue;
        }

        let operstate_path = entry.path().join("operstate");
        let is_up = std::fs::read_to_string(&operstate_path)
            .map(|s| s.trim() == "up")
            .unwrap_or(false);

        if is_up {
            up_ifaces.insert(iface_name);
        }
    }

    let mut addresses = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for ifaddr in all_addrs {
        let iface_name = &ifaddr.interface_name;
        if iface_name == "lo" || !up_ifaces.contains(iface_name) {
            continue;
        }

        if let Some(addr) = ifaddr.address {
            if let Some(sockaddr_in) = addr.as_sockaddr_in() {
                let ip = sockaddr_in.ip();
                if ip.is_loopback() {
                    continue;
                }
                let ip_str = ip.to_string();
                if seen.insert((iface_name.clone(), ip_str.clone())) {
                    addresses.push(NetworkAddress {
                        interface: iface_name.clone(),
                        ip: ip_str,
                    });
                }
            } else if let Some(sockaddr_in6) = addr.as_sockaddr_in6() {
                let ip = sockaddr_in6.ip();
                if ip.is_loopback() || ip.is_unspecified() || ip.is_unicast_link_local() {
                    continue;
                }
                let ip_str = ip.to_string();
                if seen.insert((iface_name.clone(), ip_str.clone())) {
                    addresses.push(NetworkAddress {
                        interface: iface_name.clone(),
                        ip: ip_str,
                    });
                }
            }
        }
    }

    addresses
}

#[cfg(test)]
mod tests {
    use super::{
        cpuinfo_field, parse_arm_core, parse_cpu_model_from_cpuinfo_content,
        parse_device_tree_model_bytes,
    };

    #[test]
    fn parse_cpu_model_from_model_name_field() {
        let input = "processor\t: 0\nmodel name\t: Intel(R) Xeon(R)\n";
        assert_eq!(
            parse_cpu_model_from_cpuinfo_content(Some(input)),
            Some("Intel(R) Xeon(R)".to_string())
        );
    }

    #[test]
    fn ignore_board_model_field() {
        let input = "processor\t: 0\nModel\t\t: Raspberry Pi 4 Model B Rev 1.4\n";
        assert_eq!(parse_cpu_model_from_cpuinfo_content(Some(input)), None);
    }

    #[test]
    fn parse_hardware_field() {
        let input = "processor\t: 0\nHardware\t: Rockchip RK3566\n";
        assert_eq!(cpuinfo_field(input, "Hardware"), Some("Rockchip RK3566"));
    }

    #[test]
    fn parse_cortex_a55_part() {
        let input = "processor\t: 0\nCPU part\t: 0xd05\n";
        assert_eq!(parse_arm_core(input), Some("Cortex-A55"));
    }

    #[test]
    fn parse_device_tree_model_trimmed() {
        let input = b"OEC BOX WXY4\0\n";
        assert_eq!(
            parse_device_tree_model_bytes(input),
            Some("OEC BOX WXY4".to_string())
        );
    }
}
