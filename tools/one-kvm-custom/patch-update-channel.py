"""把 One-KVM 内置升级通道切到自己的静态清单。

做四件事：
1. Cargo.toml 版本改为 3 段版本（默认 0.2.10）
2. 默认升级地址改为 https://dl.runyf.cn/one-kvm
3. 当前版本只取编译期 CARGO_PKG_VERSION，删除环境变量覆盖
4. 不再依赖 4 段版本补丁

用法：
    python3 patch-update-channel.py [源码根目录] [版本号]
"""
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"
VERSION = sys.argv[2] if len(sys.argv) > 2 else "0.2.10"
BASE_URL = "https://dl.runyf.cn/one-kvm"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    text = open(path, encoding="utf-8").read()
    if marker in text:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} times -> {old[:120]!r}")
        text = text.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"[OK] {rel}")


# 1. 包版本：只改 [package] 里的第一个 version
cargo_path = os.path.join(ROOT, "Cargo.toml")
cargo = open(cargo_path, encoding="utf-8").read()
new_cargo, n = re.subn(
    r'(?m)^version\s*=\s*"[^"]+"',
    f'version = "{VERSION}"',
    cargo,
    count=1,
)
if n != 1:
    sys.exit("[FAIL] Cargo.toml: package version not found")
if new_cargo != cargo:
    open(cargo_path, "w", encoding="utf-8", newline="\n").write(new_cargo)
    print(f"[OK] Cargo.toml -> {VERSION}")
else:
    print("[SKIP] Cargo.toml")

# 2 + 3. 更新地址与当前版本来源
patch(
    "src/update/mod.rs",
    [
        (
            'const DEFAULT_UPDATE_BASE_URL: &str = "https://update.one-kvm.cn";',
            f'const DEFAULT_UPDATE_BASE_URL: &str = "{BASE_URL}";',
        ),
        (
            '''fn current_version_for_update() -> String {
    std::env::var("ONE_KVM_UPDATE_CURRENT_VERSION")
        .ok()
        .filter(|value| !value.trim().is_empty())
        .unwrap_or_else(|| env!("CARGO_PKG_VERSION").to_string())
}''',
            '''fn current_version_for_update() -> String {
    env!("CARGO_PKG_VERSION").to_string()
}''',
        ),
    ],
    marker=BASE_URL,
)

print("升级通道补丁完成")
