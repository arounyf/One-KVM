"""overview 同时返回 stable/beta 两个 head，供前端判断当前版本是否为测试版。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "src/update/mod.rs"
s = p.read_text(encoding="utf-8")

if "pub stable_version: String" in s:
    print("[SKIP] struct already patched")
else:
    old = """pub struct UpdateOverviewResponse {
    pub success: bool,
    pub current_version: String,
    pub channel: UpdateChannel,
    pub latest_version: String,"""
    new = """pub struct UpdateOverviewResponse {
    pub success: bool,
    pub current_version: String,
    pub channel: UpdateChannel,
    pub stable_version: String,
    pub beta_version: String,
    pub latest_version: String,"""
    if old not in s:
        sys.exit("[FAIL] response struct anchor not found")
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] struct")

s = p.read_text(encoding="utf-8")
if "let stable_version = channel_head_version" in s:
    print("[SKIP] heads already computed")
else:
    old = """        let upgrade_available =
            compare_versions(&latest_version, &current_version)? == std::cmp::Ordering::Greater;"""
    new = """        let stable_version = channel_head_version(&channels, UpdateChannel::Stable);
        let beta_version = channel_head_version(&channels, UpdateChannel::Beta);
        let upgrade_available =
            compare_versions(&latest_version, &current_version)? == std::cmp::Ordering::Greater;"""
    if old not in s:
        sys.exit("[FAIL] upgrade_available anchor not found")
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] heads")

if "stable_version: stable_version.clone()" in s:
    print("[SKIP] response fields")
else:
    old = """            current_version: current_version.to_string(),
            channel,
            latest_version: latest_version.clone(),"""
    new = """            current_version: current_version.to_string(),
            channel,
            stable_version: stable_version.clone(),
            beta_version: beta_version.clone(),
            latest_version: latest_version.clone(),"""
    if old not in s:
        sys.exit("[FAIL] response construction anchor not found")
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] response fields")
