"""首页码率三档按钮：选中态改成明显的灰色底，点击后立即固定。"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/components/VideoConfigPopover.vue")
s = open(p, encoding="utf-8").read()

if "bg-muted text-foreground border-primary" in s:
    print("[SKIP] VideoConfigPopover.vue（已打过）")
    sys.exit(0)

for preset in ("Speed", "Balanced", "Quality"):
    old = f"selectedBitratePreset === '{preset}' && 'border-primary bg-primary/10'"
    new = f"selectedBitratePreset === '{preset}' && 'border-primary bg-muted text-foreground'"
    if s.count(old) != 1:
        sys.exit(f"[FAIL] {preset} 匹配 {s.count(old)} 次")
    s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 码率按钮选中态改为灰色")
