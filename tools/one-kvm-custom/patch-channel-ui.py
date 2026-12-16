"""升级通道提示文案 + 选择持久化。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")

p = ROOT / "web/src/views/SettingsView.vue"
s = p.read_text(encoding="utf-8")

old = '''                </div>
                <div class="settings-field">
                  <Label>{{ t('settings.latestVersion') }}</Label>'''
new = '''                </div>
                <p class="text-sm text-muted-foreground">
                  {{ t('settings.updateChannelHint') }}
                </p>
                <div class="settings-field">
                  <Label>{{ t('settings.latestVersion') }}</Label>'''

if "updateChannelHint" in s:
    print("[SKIP] hint already present")
else:
    if old not in s:
        sys.exit("[FAIL] template anchor not found")
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] hint inserted")

# 持久化（如果之前没改过）
old_init = '''const updateChannel = ref<UpdateChannel>(
  systemStore.version?.includes('-beta') ? 'beta' : 'stable',
)

watch(
  () => systemStore.version,
  (version) => {
    if (version?.includes('-beta')) updateChannel.value = 'beta'
  },
  { immediate: true },
)'''
new_init = '''const savedUpdateChannel = localStorage.getItem('one-kvm-update-channel')
const initialUpdateChannel: UpdateChannel =
  savedUpdateChannel === 'stable' || savedUpdateChannel === 'beta'
    ? savedUpdateChannel
    : systemStore.version?.includes('-beta')
      ? 'beta'
      : 'stable'
const updateChannel = ref<UpdateChannel>(initialUpdateChannel)

watch(
  () => systemStore.version,
  (version) => {
    if (!localStorage.getItem('one-kvm-update-channel') && version?.includes('-beta')) {
      updateChannel.value = 'beta'
    }
  },
  { immediate: true },
)'''
if "savedUpdateChannel" in s:
    print("[SKIP] persistence already present")
elif old_init in s:
    s = s.replace(old_init, new_init, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] persistence inserted")
else:
    print("[WARN] persistence anchor not found")

old_watch = '''watch(updateChannel, async () => {
  if (activeSection.value === 'about') {
    await loadUpdateOverview()
  }
})'''
new_watch = '''watch(updateChannel, async () => {
  localStorage.setItem('one-kvm-update-channel', updateChannel.value)
  if (activeSection.value === 'about') {
    await loadUpdateOverview()
  }
})'''
s = p.read_text(encoding="utf-8")
if "one-kvm-update-channel', updateChannel.value" in s:
    print("[SKIP] watch persistence already present")
elif old_watch in s:
    s = s.replace(old_watch, new_watch, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] watch persistence inserted")
else:
    print("[WARN] watch anchor not found")

print("channel UI patch done")
