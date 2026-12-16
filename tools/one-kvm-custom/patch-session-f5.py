"""会话弹窗：恢复原来的全屏对话框，只保留「F5 刷新后不再弹」的修复。

用户的原意：
- 会话被挤掉时，原来的弹窗是对的，不要改成 toast
- 但按 F5 刷新后不应该再弹一次 —— 用户就是靠刷新关掉它，然后输账号密码

因此本补丁把 App.vue 的 toast 改回原对话框；
useSessionGuard 的标记逻辑（真正登录成功过才提示、提示后清标记）保持不变，
刷新后冷启动的 401 不会再触发弹窗。

用法：
    python3 tools/one-kvm-custom/patch-session-f5.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/App.vue", [
    (
        "import { computed, KeepAlive, onMounted, watch } from 'vue'",
        "import { computed, KeepAlive, onMounted } from 'vue'",
    ),
    (
        "import { startSessionWatch, useSessionGuard, markSessionActive } from '@/composables/useSessionGuard'\n"
        "import { toast } from 'vue-sonner'",
        "import { startSessionWatch, useSessionGuard, markSessionActive } from '@/composables/useSessionGuard'\n"
        "import { Button } from '@/components/ui/button'",
    ),
    (
        """
// 会话结束：只弹一次不阻塞的提示，刷新页面不会重复出现
watch(sessionEndReason, (reason) => {
  if (!reason) return
  toast.error(
    reason === 'taken_over' ? t('auth.sessionTakenOver') : t('auth.sessionExpiredTitle'),
    {
      description: reason === 'taken_over'
        ? t('auth.sessionTakenOverDesc')
        : t('auth.sessionExpiredDesc'),
      duration: 10000,
      action: {
        label: t('auth.signInAgain'),
        onClick: goToLogin,
      },
    },
  )
  clearSessionEnd()
})
""",
        "",
    ),
    (
        "  <Toaster\n",
        """  <div
    v-if="sessionEndReason"
    class="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm"
  >
    <div class="w-full max-w-sm rounded-xl border bg-background p-5 shadow-2xl">
      <h2 class="text-base font-semibold">
        {{ sessionEndReason === 'taken_over'
          ? t('auth.sessionTakenOver')
          : t('auth.sessionExpiredTitle') }}
      </h2>
      <p class="mt-2 text-sm leading-6 text-muted-foreground">
        {{ sessionEndReason === 'taken_over'
          ? t('auth.sessionTakenOverDesc')
          : t('auth.sessionExpiredDesc') }}
      </p>
      <div class="mt-4 flex justify-end">
        <Button size="sm" @click="goToLogin()">{{ t('auth.signInAgain') }}</Button>
      </div>
    </div>
  </div>
  <Toaster
""",
    ),
], marker='v-if="sessionEndReason"')

print("会话弹窗恢复补丁完成（保留 F5 后不再弹）")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
