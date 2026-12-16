"""把底包状态从「在线升级」卡片移到「版本与系统」卡片。"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    text = open(path, encoding="utf-8").read()
    if marker in text:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} times -> {old[:100]!r}")
        text = text.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"[OK] {rel}")


# ---------------------------------------------------------------- AboutSystemCards

patch(
    "web/src/components/AboutSystemCards.vue",
    [
        (
            "import { useSystemStore } from '@/stores/system'",
            "import { useSystemStore } from '@/stores/system'\nimport { updateApi, type BaseImageStatus } from '@/api'",
        ),
        (
            "const failed = ref(false)",
            "const failed = ref(false)\nconst baseStatus = ref<BaseImageStatus | null>(null)",
        ),
        (
            "    await system.fetchSystemInfo()",
            """    await system.fetchSystemInfo()
    try {
      baseStatus.value = await updateApi.base()
    } catch {
      baseStatus.value = null
    }""",
        ),
        (
            "const fields = computed(() => [",
            """function baseStatusText(): string {
  switch (baseStatus.value?.state) {
    case 'ok':
      return t('settingsUi.baseUpToDate')
    case 'outdated':
      return t('settingsUi.baseOutdated')
    case 'offline':
      return t('settingsUi.baseOffline')
    default:
      return t('settingsUi.baseUnknown')
  }
}

const fields = computed(() => [""",
        ),
        (
            """  [t('settingsUi.kernel'), host.value?.kernel || '—'],
  [t('settingsUi.hostname'), system.deviceInfo?.hostname || '—'],
])""",
            """  [t('settingsUi.kernel'), host.value?.kernel || '—'],
  [
    t('settingsUi.baseCurrent'),
    baseStatus.value?.current.known
      ? baseStatus.value.current.version
      : t('settingsUi.unavailable'),
  ],
  [t('settingsUi.baseLatest'), baseStatus.value?.latest?.latest || t('settingsUi.unavailable')],
  [t('settingsUi.baseStatus'), baseStatusText()],
  [t('settingsUi.hostname'), system.deviceInfo?.hostname || '—'],
])""",
        ),
    ],
    marker="baseStatusText",
)

# ---------------------------------------------------------------- SettingsView 清理

sv = os.path.join(ROOT, "web/src/views/SettingsView.vue")
text = open(sv, encoding="utf-8").read()

start_marker = '<section class="space-y-2 border-t pt-4">'
end_marker = '<section class="update-release-notes">'
if start_marker in text and end_marker in text:
    start = text.index(start_marker)
    end = text.index(end_marker, start)
    text = text[:start] + text[end:]
    print("[OK] SettingsView template base block removed")
else:
    print("[SKIP] SettingsView template base block")

for old, new in [
    ("\n  type BaseImageStatus,", ""),
    ("\nconst baseStatus = ref<BaseImageStatus | null>(null)", ""),
    ("\n    await loadBaseStatus()", ""),
]:
    if old in text:
        text = text.replace(old, new, 1)
        print(f"[OK] SettingsView removed {old.strip()[:50]}")
    else:
        print(f"[SKIP] SettingsView {old.strip()[:50]}")

func_start = "async function loadBaseStatus() {"
func_end = "function updateStatusBadgeText(): string {"
if func_start in text and func_end in text:
    start = text.index(func_start)
    end = text.index(func_end, start)
    text = text[:start] + text[end:]
    print("[OK] SettingsView base functions removed")

open(sv, "w", encoding="utf-8", newline="\n").write(text)

# ---------------------------------------------------------------- i18n settingsUi

ZH = """    baseCurrent: '当前底包',
    baseLatest: '最新底包',
    baseStatus: '底包状态',
    baseUpToDate: '已是最新',
    baseOutdated: '有新底包，请手动刷写',
    baseUnknown: '无法识别当前底包',
    baseOffline: '暂时无法检查',
"""

EN = """    baseCurrent: 'Current Base',
    baseLatest: 'Latest Base',
    baseStatus: 'Base Status',
    baseUpToDate: 'Up to date',
    baseOutdated: 'New base available, flash manually',
    baseUnknown: 'Current base unknown',
    baseOffline: 'Unable to check',
"""

patch(
    "web/src/i18n/zh-CN.ts",
    [(("    hostname: '主机名',\n"), "    hostname: '主机名',\n" + ZH)],
    marker="hostname: '主机名',\n    baseCurrent:",
)

patch(
    "web/src/i18n/en-US.ts",
    [(("    hostname: 'Hostname',\n"), "    hostname: 'Hostname',\n" + EN)],
    marker="hostname: 'Hostname',\n    baseCurrent:",
)

print("底包状态 UI 整合完成")
