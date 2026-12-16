"""首页码率按钮：去掉小字速率，选中态用 secondary（灰色按下）。"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/components/VideoConfigPopover.vue")
s = open(p, encoding="utf-8").read()

if 'aria-pressed="selectedBitratePreset' in s:
    print("[SKIP] VideoConfigPopover.vue（已打过）")
    sys.exit(0)

# 删掉不再使用的码率显示函数
old_funcs = """function profileKbps(preset: 'Speed' | 'Balanced' | 'Quality'): number {
  const p = configStore.stream?.bitrate_profiles
  if (!p) return preset === 'Speed' ? 1000 : preset === 'Balanced' ? 4000 : 8000
  return preset === 'Speed' ? p.speed_kbps : preset === 'Balanced' ? p.balanced_kbps : p.quality_kbps
}

function formatProfileKbps(preset: 'Speed' | 'Balanced' | 'Quality'): string {
  const kbps = profileKbps(preset)
  return kbps >= 1000 ? `${Math.round(kbps / 100) / 10} Mbps` : `${kbps} kbps`
}

"""
if s.count(old_funcs) != 1:
    sys.exit(f"[FAIL] 函数块匹配 {s.count(old_funcs)} 次")
s = s.replace(old_funcs, "", 1)

for preset in ("Speed", "Balanced", "Quality"):
    old = f"""              <Button
                variant="outline"
                size="sm"
                :class="{{[
                  'h-auto py-1.5 px-2 flex flex-col items-center gap-0.5',
                  selectedBitratePreset === '{preset}' && 'border-primary bg-muted text-foreground'
                ]}}"
                :disabled="applyingBitrate"
                @click="handleBitratePresetChange('{preset}')"
              >"""
    new = f"""              <Button
                :variant="selectedBitratePreset === '{preset}' ? 'secondary' : 'outline'"
                size="sm"
                class="h-auto py-1.5 px-2 flex flex-col items-center gap-0.5"
                :class="selectedBitratePreset === '{preset}' ? 'border-primary shadow-inner' : ''"
                :aria-pressed="selectedBitratePreset === '{preset}'"
                :disabled="applyingBitrate"
                @click="handleBitratePresetChange('{preset}')"
              >"""
    if s.count(old) != 1:
        sys.exit(f"[FAIL] {preset} 按钮匹配 {s.count(old)} 次")
    s = s.replace(old, new, 1)

# 去掉速率小字
for preset in ("Speed", "Balanced", "Quality"):
    old = f"""                <span class="text-[9px] text-muted-foreground">{{{{ formatProfileKbps('{preset}') }}}}</span>\n"""
    if s.count(old) != 1:
        sys.exit(f"[FAIL] {preset} 速率小字匹配 {s.count(old)} 次")
    s = s.replace(old, "", 1)

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 码率按钮：去掉小字，选中用 secondary 灰色")
