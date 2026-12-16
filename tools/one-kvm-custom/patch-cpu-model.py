"""修正「处理器」显示：优先真实 CPU，不再把设备树板卡型号当 CPU。

- x86: model name
- ARM BSP: Hardware + CPU part（如 Rockchip RK3566 + Cortex-A55）
- 无 cpuinfo 型号时: 从 /proc/device-tree/compatible 取 SoC（忽略板卡型号）
- 设备树 model（OEC BOX WXY4）只作为板卡型号，不再当 CPU
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    if marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} times -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


OLD_FN = '''fn get_cpu_model() -> String {
    let cpuinfo = std::fs::read_to_string("/proc/cpuinfo").ok();

    if let Some(model) = parse_cpu_model_from_cpuinfo_content(cpuinfo.as_deref()) {
        return model;
    }

    if let Some(model) = read_device_tree_model() {
        return model;
    }

    if let Some(content) = cpuinfo.as_deref() {
        let cores = content
            .lines()
            .filter(|line| line.starts_with("processor"))
            .count();
        if cores > 0 {
            return format!("{} {}C", std::env::consts::ARCH, cores);
        }
    }

    std::env::consts::ARCH.to_string()
}

fn parse_cpu_model_from_cpuinfo_content(content: Option<&str>) -> Option<String> {
    let content = content?;

    content
        .lines()
        .find(|line| line.starts_with("model name") || line.starts_with("Model"))
        .and_then(|line| line.split(':').nth(1))
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

fn read_device_tree_model() -> Option<String> {'''

NEW_FN = '''fn get_cpu_model() -> String {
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
    for entry in text.split('\\0') {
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
fn read_device_tree_model() -> Option<String> {'''

OLD_TESTS = '''#[cfg(test)]
mod tests {
    use super::{parse_cpu_model_from_cpuinfo_content, parse_device_tree_model_bytes};

    #[test]
    fn parse_cpu_model_from_model_name_field() {
        let input = "processor\\t: 0\\nmodel name\\t: Intel(R) Xeon(R)\\n";
        assert_eq!(
            parse_cpu_model_from_cpuinfo_content(Some(input)),
            Some("Intel(R) Xeon(R)".to_string())
        );
    }

    #[test]
    fn parse_cpu_model_from_model_field() {
        let input = "processor\\t: 0\\nModel\\t\\t: Raspberry Pi 4 Model B Rev 1.4\\n";
        assert_eq!(
            parse_cpu_model_from_cpuinfo_content(Some(input)),
            Some("Raspberry Pi 4 Model B Rev 1.4".to_string())
        );
    }

    #[test]
    fn parse_device_tree_model_trimmed() {
        let input = b"Onething OEC Box\\0\\n";
        assert_eq!(
            parse_device_tree_model_bytes(input),
            Some("Onething OEC Box".to_string())
        );
    }
}'''

NEW_TESTS = '''#[cfg(test)]
mod tests {
    use super::{
        cpuinfo_field, parse_arm_core, parse_cpu_model_from_cpuinfo_content,
        parse_device_tree_model_bytes,
    };

    #[test]
    fn parse_cpu_model_from_model_name_field() {
        let input = "processor\\t: 0\\nmodel name\\t: Intel(R) Xeon(R)\\n";
        assert_eq!(
            parse_cpu_model_from_cpuinfo_content(Some(input)),
            Some("Intel(R) Xeon(R)".to_string())
        );
    }

    #[test]
    fn ignore_board_model_field() {
        let input = "processor\\t: 0\\nModel\\t\\t: Raspberry Pi 4 Model B Rev 1.4\\n";
        assert_eq!(parse_cpu_model_from_cpuinfo_content(Some(input)), None);
    }

    #[test]
    fn parse_hardware_field() {
        let input = "processor\\t: 0\\nHardware\\t: Rockchip RK3566\\n";
        assert_eq!(cpuinfo_field(input, "Hardware"), Some("Rockchip RK3566"));
    }

    #[test]
    fn parse_cortex_a55_part() {
        let input = "processor\\t: 0\\nCPU part\\t: 0xd05\\n";
        assert_eq!(parse_arm_core(input), Some("Cortex-A55"));
    }

    #[test]
    fn parse_device_tree_model_trimmed() {
        let input = b"OEC BOX WXY4\\0\\n";
        assert_eq!(
            parse_device_tree_model_bytes(input),
            Some("OEC BOX WXY4".to_string())
        );
    }
}'''

patch(
    "src/diagnostics/linux.rs",
    [
        (OLD_FN, NEW_FN),
        (OLD_TESTS, NEW_TESTS),
        (
            "fn parse_device_tree_model_bytes(bytes: &[u8]) -> Option<String> {",
            "#[cfg(test)]\nfn parse_device_tree_model_bytes(bytes: &[u8]) -> Option<String> {",
        ),
    ],
    marker="compose_cpu_model",
)

print("CPU 型号识别补丁完成")
