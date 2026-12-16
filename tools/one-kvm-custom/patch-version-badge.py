"""软件版本行：稳定版无标签，测试版右侧显示 beta。"""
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
        if s.count(old) != 1:
            sys.exit(f"[FAIL] {rel}: matched {s.count(old)} -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print(f"[OK] {rel}")


patch(
    "web/src/api/index.ts",
    [
        (
            """  channel: UpdateChannel
  latest_version: string""",
            """  channel: UpdateChannel
  stable_version: string
  beta_version: string
  latest_version: string""",
        )
    ],
    marker="stable_version: string",
)

patch(
    "web/src/components/AboutSystemCards.vue",
    [
        (
            "const baseStatus = ref<BaseImageStatus | null>(null)",
            "const baseStatus = ref<BaseImageStatus | null>(null)\nconst stableVersion = ref('')",
        ),
        (
            """    try {
      baseStatus.value = await updateApi.base()
    } catch {
      baseStatus.value = null
    }""",
            """    try {
      baseStatus.value = await updateApi.base()
    } catch {
      baseStatus.value = null
    }
    try {
      const overview = await updateApi.overview('stable')
      stableVersion.value = overview.stable_version
    } catch {
      stableVersion.value = ''
    }""",
        ),
        (
            "const fields = computed(() => [",
            """const isBeta = computed(() => {
  const version = system.version
  return !!version && !!stableVersion.value && version !== stableVersion.value
})

const fields = computed(() => [""",
        ),
        (
            "  [t('settingsUi.softwareVersion'), system.version ? `One-KVM v${system.version}` : '—'],\n",
            "",
        ),
        (
            """  const copied = await clipboard.copy(
    fields.value.map(([key, value]) => `${key}: ${value}`).join('\\n'),
  )""",
            """  const versionLine = `${t('settingsUi.softwareVersion')}: One-KVM v${
    system.version || '—'
  }${isBeta.value ? ' (beta)' : ''}`
  const copied = await clipboard.copy(
    [versionLine, ...fields.value.map(([key, value]) => `${key}: ${value}`)].join('\\n'),
  )""",
        ),
        (
            """      <dl class="system-info-grid">
        <div v-for="[key, value] in fields" :key="key">""",
            """      <dl class="system-info-grid">
        <div>
          <dt>{{ t('settingsUi.softwareVersion') }}</dt>
          <dd>
            {{ system.version ? `One-KVM v${system.version}` : '—' }}
            <span
              v-if="isBeta"
              class="ml-2 inline-flex items-center rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 dark:bg-amber-900/60 dark:text-amber-200"
              >beta</span
            >
          </dd>
        </div>
        <div v-for="[key, value] in fields" :key="key">""",
        ),
    ],
    marker="isBeta",
)

print("版本标签补丁完成")
