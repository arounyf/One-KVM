#!/usr/bin/env python3
"""在“启动 / 装机”组补上 F1 和 Esc。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:120]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


def main():
    patch(
        "web/src/lib/keyboardShortcuts.ts",
        [
            (
                "  combination('boot-f2', 'F2', [Key.F2]),\n",
                "  combination('boot-f1', 'F1', [Key.F1]),\n"
                "  combination('boot-f2', 'F2', [Key.F2]),\n",
            ),
            (
                "  combination('boot-f12', 'F12', [Key.F12]),\n"
                "]\n",
                "  combination('boot-f12', 'F12', [Key.F12]),\n"
                "  combination('boot-esc', 'Esc', [Key.Escape]),\n"
                "]\n",
            ),
        ],
    )

    patch(
        "web/src/components/KeyboardShortcutsPanel.vue",
        [
            (
                "  { title: t('shortcuts.bootGroup'), items: bootShortcuts, cols: 'grid-cols-4', help: false },\n",
                "  { title: t('shortcuts.bootGroup'), items: bootShortcuts, cols: 'grid-cols-5', help: false },\n",
            ),
        ],
    )

    patch(
        "web/src/i18n/zh-CN.ts",
        [
            (
                '      \'boot-f2\': "BIOS / UEFI 设置（F2）",\n',
                '      \'boot-f1\': "BIOS 设置（部分 ThinkPad / 笔记本）",\n'
                '      \'boot-f2\': "BIOS / UEFI 设置（F2）",\n',
            ),
            (
                '      \'boot-f12\': "启动菜单（戴尔 / 联想等）",\n',
                '      \'boot-f12\': "启动菜单（戴尔 / 联想等）",\n'
                '      \'boot-esc\': "启动菜单（部分品牌）",\n',
            ),
        ],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [
            (
                '      \'boot-f2\': "BIOS / UEFI setup (F2)",\n',
                '      \'boot-f1\': "BIOS setup (some ThinkPad / laptops)",\n'
                '      \'boot-f2\': "BIOS / UEFI setup (F2)",\n',
            ),
            (
                '      \'boot-f12\': "Boot menu (Dell / Lenovo, etc.)",\n',
                '      \'boot-f12\': "Boot menu (Dell / Lenovo, etc.)",\n'
                '      \'boot-esc\': "Boot menu (some vendors)",\n',
            ),
        ],
    )

    print("F1 / Esc 补齐")


if __name__ == "__main__":
    main()
