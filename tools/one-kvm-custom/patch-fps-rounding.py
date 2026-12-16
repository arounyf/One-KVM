"""帧率显示统一四舍五入到整数。

原来 formatFpsValue 保留两位小数（60.22fps），对 KVM 场景没有意义；
状态条、详情、统计面板都走这个函数，改一处即可。

用法：
    python3 tools/one-kvm-custom/patch-fps-rounding.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

path = os.path.join(ROOT, "web/src/lib/fps.ts")
s = open(path, encoding="utf-8").read()

old = """export function formatFpsValue(fps: number): string {
  if (!Number.isFinite(fps)) return '0'

  const rounded = Math.round(fps * 100) / 100
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/\\.?0+$/, '')
}"""
new = """export function formatFpsValue(fps: number): string {
  if (!Number.isFinite(fps)) return '0'
  return String(Math.round(fps))
}"""

marker = "return String(Math.round(fps))"
if marker in s:
    print("[SKIP] fps.ts（已打过）")
elif old in s:
    open(path, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
    print("[OK] fps.ts 帧率显示四舍五入")
else:
    sys.exit("[FAIL] fps.ts 锚点不匹配")
