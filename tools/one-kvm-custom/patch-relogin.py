"""重新登录提示（会话被挤掉 / 过期时弹遮罩框，参考 JetKVM）。

用法（在构建机 6.12 的 /root/One-KVM 上，脚本目录里带着 web/ 三个文件）：
    python3 tools/one-kvm-custom/patch-relogin.py [仓库根目录]

做了什么：
- web/src/composables/useSessionGuard.ts（新文件）：全局会话状态 + 每 5 秒轮询
  /api/auth/check。WebSocket 不会因为会话撤销而断开，所以必须主动探测。
- web/src/api/request.ts：401 且文案是 session expired / logged in elsewhere 时通知。
  「单纯未登录」不弹，否则登录页会被误判。
- web/src/views/LoginView.vue：登录成功后收起弹窗。
- web/src/App.vue：遮罩对话框 + 启动轮询。
- i18n 中英文案。
"""
import os
import shutil
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/One-KVM"
HERE = os.path.dirname(os.path.abspath(__file__))


def patch(rel, pairs):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 三个整文件（2026-11-20 从定制版取出，已在下游实测） ----
for rel in (
    "web/src/composables/useSessionGuard.ts",
    "web/src/api/request.ts",
    "web/src/views/LoginView.vue",
):
    src = os.path.join(HERE, rel)
    if not os.path.exists(src):
        sys.exit(f"[FAIL] 缺少 {src}")
    shutil.copyfile(src, os.path.join(ROOT, rel))
    print(f"[OK] {rel}（覆盖）")


# ---- 2) App.vue：遮罩对话框 + 启动轮询 ----
patch("web/src/App.vue", [
    (
        "import { useTheme } from '@/composables/useTheme'",
        "import { useTheme } from '@/composables/useTheme'\n"
        "import { startSessionWatch, useSessionGuard } from '@/composables/useSessionGuard'\n"
        "import { Button } from '@/components/ui/button'",
    ),
    (
        "const { isDark } = useTheme()",
        "const { isDark } = useTheme()\n"
        "const { sessionEndReason, clearSessionEnd } = useSessionGuard()\n"
        "\n"
        "function goToLogin() {\n"
        "  clearSessionEnd()\n"
        "  router.push('/login')\n"
        "}",
    ),
    (
        "onMounted(async () => {\n  try {",
        "onMounted(async () => {\n"
        "  // 会话被别处登录挤掉 / 过期时弹「重新登录」，WebSocket 不会因此断开，必须主动轮询\n"
        "  startSessionWatch()\n"
        "  try {",
    ),
    (
        "  <Toaster",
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
  <Toaster""",
    ),
])


# ---- 3) i18n ----
patch("web/src/i18n/zh-CN.ts", [
    (
        "    loggedInElsewhere: '已在别处登录',",
        """    loggedInElsewhere: '已在别处登录',
    sessionTakenOver: '会话已被接管',
    sessionTakenOverDesc: '你的账号已在其他设备登录，当前会话已失效。重新登录会把这台设备接管回来。',
    sessionExpiredTitle: '会话已过期',
    sessionExpiredDesc: '登录状态已超时，请重新登录。',
    signInAgain: '重新登录',""",
    ),
])
patch("web/src/i18n/en-US.ts", [
    (
        "    loggedInElsewhere: 'Logged in elsewhere',",
        """    loggedInElsewhere: 'Logged in elsewhere',
    sessionTakenOver: 'Session taken over',
    sessionTakenOverDesc: 'Your account signed in on another device, so this session ended. Sign in again to take this device back.',
    sessionExpiredTitle: 'Session expired',
    sessionExpiredDesc: 'Your login has timed out. Please sign in again.',
    signInAgain: 'Sign in again',""",
    ),
])

print("重新登录提示补丁完成")
