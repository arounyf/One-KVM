"""在软件版本旁加 runyf 徽标，标明非官方分支构建。"""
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
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


patch(
    "web/src/components/AboutSystemCards.vue",
    [
        (
            '              >beta</span\n            >\n',
            '''              >beta</span
            >
            <span
              class="ml-2 inline-flex items-center rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600 dark:bg-slate-800/60 dark:text-slate-300"
              :title="t('settingsUi.forkBuildHint')"
              >{{ t('settingsUi.forkBuild') }}</span
            >
''',
        )
    ],
    marker="forkBuild",
)

patch(
    "web/src/i18n/settings-ui.ts",
    [
        (
            "  deviceModel: '设备型号',",
            "  deviceModel: '设备型号',\n  forkBuild: 'runyf',\n  forkBuildHint: '非官方分支构建，包含本地优化',",
        ),
        (
            "  deviceModel: 'Device Model',",
            "  deviceModel: 'Device Model',\n  forkBuild: 'runyf',\n  forkBuildHint: 'Unofficial fork build with local optimizations',",
        ),
    ],
    marker="forkBuild",
)

print("runyf 徽标补丁完成")
