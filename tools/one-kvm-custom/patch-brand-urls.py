"""把项目里的官方地址换成自己的仓库与文档站。

替换范围：
- Cargo.toml repository
- systemd unit Documentation
- deb control Homepage
- Web UI 的项目/文档/反馈链接
- README 中的仓库、文档、issue 链接

不改：NOTICE、copyright、依赖库归属声明等许可证相关内容。
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"
REPO = "https://github.com/arounyf/One-KVM"
DOCS = "https://docs.runyf.cn/kvm/"
OLD_REPO = "https://github.com/mofeng-git/One-KVM"
OLD_DOCS = "https://docs.one-kvm.cn/"


def patch_file(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        print(f"[MISS] {rel}")
        return
    text = open(path, encoding="utf-8").read()
    if marker in text:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = text.count(old)
        if count == 0:
            print(f"[WARN] {rel}: no match -> {old[:80]!r}")
            continue
        text = text.replace(old, new)
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"[OK] {rel}")


patch_file(
    "Cargo.toml",
    [(f'repository = "{OLD_REPO}"', f'repository = "{REPO}"')],
    marker=REPO,
)

patch_file(
    "build/one-kvm.service",
    [(f"Documentation={OLD_REPO}", f"Documentation={DOCS}")],
    marker=DOCS,
)

patch_file(
    "build/debian/control.tpl",
    [(f"Homepage: {OLD_REPO}", f"Homepage: {REPO}")],
    marker=REPO,
)

patch_file(
    "web/src/views/SettingsView.vue",
    [(f"{OLD_REPO}/releases", f"{REPO}/releases")],
    marker=f"{REPO}/releases",
)

patch_file(
    "web/src/components/AboutSystemCards.vue",
    [
        (f'"{OLD_REPO}"', f'"{REPO}"'),
        (f'"{OLD_REPO}/issues"', f'"{REPO}/issues"'),
        (f'"{OLD_DOCS}"', f'"{DOCS}"'),
    ],
    marker=REPO,
)

# README：先把 Python 分支的旧链接去掉，避免换成 GitHub 后 404
readme_pairs = [
    (
        "> **One-KVM Python** 已停止开发，如有需要可访问 <https://github.com/mofeng-git/One-KVM/tree/python>。",
        "> **One-KVM Python** 已停止开发。",
    ),
    (
        "> **One-KVM (Python)** is no longer maintained. If you still need it, see <https://github.com/mofeng-git/One-KVM/tree/python>.",
        "> **One-KVM (Python)** is no longer maintained.",
    ),
    (
        """  [![GitHub Release](https://img.shields.io/github/v/release/mofeng-git/One-KVM)](https://github.com/mofeng-git/One-KVM/releases)
  [![GitHub stars](https://img.shields.io/github/stars/mofeng-git/One-KVM?style=social)](https://github.com/mofeng-git/One-KVM/stargazers)
  [![GitHub forks](https://img.shields.io/github/forks/mofeng-git/One-KVM?style=social)](https://github.com/mofeng-git/One-KVM/network/members)
  [![GitHub issues](https://img.shields.io/github/issues/mofeng-git/One-KVM)](https://github.com/mofeng-git/One-KVM/issues)""",
        f"""  <a href="{REPO}">项目仓库</a> · <a href="{DOCS}">使用文档</a>""",
    ),
    (
        """  [![GitHub Release](https://img.shields.io/github/v/release/mofeng-git/One-KVM)](https://github.com/mofeng-git/One-KVM/releases)
  [![GitHub stars](https://img.shields.io/github/stars/mofeng-git/One-KVM?style=social)](https://github.com/mofeng-git/One-KVM/stargazers)
  [![GitHub forks](https://img.shields.io/github/forks/mofeng-git/One-KVM?style=social)](https://github.com/mofeng-git/One-KVM/network/members)
  [![GitHub issues](https://img.shields.io/github/issues/mofeng-git/One-KVM)](https://github.com/mofeng-git/One-KVM/issues)""",
        f"""  <a href="{REPO}">Repository</a> · <a href="{DOCS}">Documentation</a>""",
    ),
    (
        "[One-KVM Rust 文档站点](https://docs.one-kvm.cn/)",
        f"[One-KVM Rust 文档站点]({DOCS})",
    ),
    (
        "[One-KVM Rust documentation](https://docs.one-kvm.cn/)",
        f"[One-KVM Rust documentation]({DOCS})",
    ),
]

for name in ("README.md", "README.en.md"):
    path = os.path.join(ROOT, name)
    text = open(path, encoding="utf-8").read()
    if REPO in text:
        print(f"[SKIP] {name}")
        continue
    for old, new in readme_pairs:
        text = text.replace(old, new)
    text = text.replace(OLD_REPO, REPO).replace(OLD_DOCS, DOCS)
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"[OK] {name}")

print("品牌地址补丁完成")
