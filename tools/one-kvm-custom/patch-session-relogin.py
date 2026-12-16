"""修复：点「重新登录」跳到登录页后又弹一次会话被接管。

原因：路由守卫每次导航结束都会按 authStore.isAuthenticated 调 markSessionActive()。
会话被挤掉后 authStore 里仍是 true（前端没同步失效），点重新登录跳 /login 时
又重新打了“有效会话”标记，下一次 401 就再次触发弹窗。

改法：路由守卫不再按内存状态打标记（它可能是过期的）。
标记只由三种真实事件更新：
- 登录成功（auth store）
- /api/auth/check 返回 200（轮询 / App 启动校验）
- 退出登录（清标记）

用法：
    python3 tools/one-kvm-custom/patch-session-relogin.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

path = os.path.join(ROOT, "web/src/router/index.ts")
s = open(path, encoding="utf-8").read()

marker = "router guard no longer marks active"
if marker in s:
    print("[SKIP] router/index.ts（已打过）")
    sys.exit(0)

pairs = [
    (
        "import { markSessionActive, notifySessionEnd } from '@/composables/useSessionGuard'",
        "import { notifySessionEnd } from '@/composables/useSessionGuard'",
    ),
    (
        """  if (authStore.isAuthenticated) markSessionActive()
  next()""",
        """  // router guard no longer marks active: authStore.isAuthenticated can be stale
  // after a takeover, which made "重新登录" re-arm the marker and pop again.
  next()""",
    ),
]
for old, new in pairs:
    n = s.count(old)
    if n != 1:
        sys.exit(f"[FAIL] 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
    s = s.replace(old, new, 1)

open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] router/index.ts 不再用内存登录态打会话标记")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
