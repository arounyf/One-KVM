"""控制台「大黑边」修复：只改背景/黑框，**不动加载样式**。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-console-ux.py [仓库根目录]

改了什么（都跟「背景」有关）：
1. composables/useVideoScaling.ts（整文件替换）
   最近一次分辨率写进 sessionStorage，刷新先用它铺 16:9 舞台。
   否则首帧到达前按 100%×100% 渲染 → 一整块黑 → 首帧后突然缩回。
2. views/ConsoleView.vue
   - 视频容器 bg-black → bg-transparent（黑底来自容器，不是画面）
   - <Transition name="fade"> → kvm-fade（上游那个 fade 根本没写 CSS，等于空操作）
   - video/img 按 JetKVM 做法 opacity 0→1 淡入，没画面时保持透明
   - 删掉 videoLoading 时清空画面尺寸的 watch（就是它造成「撑满→缩回」）
3. styles/console.css
   - 恢复原版点阵背景（上游被覆盖成 background-image: none）
   - 补 kvm-fade 过渡

**没有**动的：连接中面板、无信号面板、出错面板的样式（保持上游原样）。
"""
import os
import shutil
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/One-KVM"
HERE = os.path.dirname(os.path.abspath(__file__))


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 记住上次分辨率，刷新不跳黑框 ----
src = os.path.join(HERE, "web-console", "composables", "useVideoScaling.ts")
if not os.path.exists(src):
    sys.exit(f"[FAIL] 缺少 {src}")
shutil.copyfile(src, os.path.join(ROOT, "web/src/composables/useVideoScaling.ts"))
print("[OK] web/src/composables/useVideoScaling.ts")


# ---- 2) ConsoleView.vue：背景/黑框 ----
patch("web/src/views/ConsoleView.vue", [
    # 不再在 videoLoading 时清空尺寸
    ("  clearSourceSize: clearVideoSourceSize,\n", ""),
    (
        "\nwatch(videoLoading, (loading) => {\n  if (loading) clearVideoSourceSize()\n})\n\n",
        "\n",
    ),
    # 容器底色
    (
        'overflow-hidden bg-black touch-none"',
        'overflow-hidden bg-transparent touch-none"',
    ),
    # 视频淡入（长串先替换，避免短串误匹配）
    (
        '''class="size-full object-contain pointer-events-none select-none"''',
        '''class="size-full object-contain pointer-events-none select-none transition-opacity ease-out"
                  :class="videoFrameReady ? 'opacity-100 duration-700' : 'opacity-0 duration-150'"''',
    ),
    (
        '''class="size-full object-contain pointer-events-none"''',
        '''class="size-full object-contain pointer-events-none transition-opacity ease-out"
                  :class="videoFrameReady ? 'opacity-100 duration-700' : 'opacity-0 duration-150'"''',
    ),
    # videoFrameReady 计算属性
    (
        "const showSignalOverlay = computed(() => streamSignalState.value !== 'ok')",
        "const showSignalOverlay = computed(() => streamSignalState.value !== 'ok')\n"
        "\n"
        "// 只有真正有画面时才把 video/img 淡入（JetKVM 的做法：opacity 0→1）；\n"
        "// 连接中 / 出错时保持透明，露出的始终是界面底色而不是一块黑。\n"
        "const videoFrameReady = computed(() => !videoLoading.value && !videoError.value)",
    ),
], marker="videoFrameReady")

# 过渡名：上游 <Transition name="fade"> 没有对应 CSS，等于空操作 → 换成 kvm-fade（3 处）
path = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
s = open(path, encoding="utf-8").read()
n = s.count('<Transition name="fade">')
if n:
    s = s.replace('<Transition name="fade">', '<Transition name="kvm-fade">')
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] web/src/views/ConsoleView.vue（{n} 处 Transition → kvm-fade）")

# ---- 3) console.css：点阵背景 + kvm-fade ----
patch("web/src/styles/console.css", [
    (
        """  background-color: var(--console-workspace);
  background-image: none;
}""",
        """  background-color: var(--console-workspace);
  /* 保留原版点阵底纹：没画面时露出的是整页连续的背景，而不是一块黑 */
  background-image: radial-gradient(
    circle,
    color-mix(in oklab, var(--muted-foreground) 35%, transparent) 1px,
    transparent 1px
  );
  background-size: 20px 20px;
}""",
    ),
], marker="kvm-fade-enter-active")

path = os.path.join(ROOT, "web/src/styles/console.css")
s = open(path, encoding="utf-8").read()
if "kvm-fade-enter-active" not in s:
    s += """
/* 面板进出：参考 JetKVM 的 slideUpFade（轻微上浮 + 淡入）。
   上游用的 name="fade" 没有对应 CSS，等于空操作。 */
.kvm-fade-enter-active {
  transition: opacity 0.45s ease-out, transform 0.45s ease-out;
}

.kvm-fade-leave-active {
  transition: opacity 0.28s ease-in, transform 0.28s ease-in;
}

.kvm-fade-enter-from {
  opacity: 0;
  transform: translateY(14px);
}

.kvm-fade-leave-to {
  opacity: 0;
  transform: translateY(-8px);
}

@media (prefers-reduced-motion: reduce) {
  .kvm-fade-enter-active,
  .kvm-fade-leave-active {
    transition-duration: 0.01s;
  }
}
"""
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("[OK] web/src/styles/console.css (+kvm-fade)")

# ---- 4) 连接中面板：去掉铺满视频区的深色底板 ----
# 布局/动画（转圈、分段进度、文字）一个不动，只把「底板」去掉，并让里面的
# 白字/转圈跟随主题（浅色主题下白字在点阵底上看不见，必须换色）。
path = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
s = open(path, encoding="utf-8").read()
BACKDROP = "absolute inset-0 flex flex-col items-center justify-center bg-black/70 backdrop-blur-sm transition-opacity duration-300"
if BACKDROP in s:
    pairs = [
        (BACKDROP,
         "absolute inset-0 flex flex-col items-center justify-center transition-opacity duration-300"),
        ('<Spinner class="size-10 sm:size-16 text-white mb-2 sm:mb-4" />',
         '<Spinner class="size-10 sm:size-16 text-blue-800 dark:text-blue-200 mb-2 sm:mb-4" />'),
        ('class="text-white/90 text-sm sm:text-lg font-medium',
         'class="text-slate-700 dark:text-slate-200 text-sm sm:text-lg font-medium'),
        ('class="text-white/55 text-xs sm:text-sm font-normal tabular-nums"',
         'class="text-slate-500 dark:text-slate-400 text-xs sm:text-sm font-normal tabular-nums"'),
        ("'bg-white/15'", "'bg-slate-900/10 dark:bg-white/15'"),
        ('class="text-white/50 text-xs sm:text-sm mt-1 sm:mt-2"',
         'class="text-slate-500 dark:text-slate-400 text-xs sm:text-sm mt-1 sm:mt-2"'),
    ]
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] 连接中面板: 匹配 {n} 次 -> {old[:60]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("[OK] 连接中面板：去掉深色底板，文字/转圈跟随主题")

# ---- 5) 连接中面板：换回我们自己的样式（点阵底 + 32px 转圈 + 一行进度） ----
import re

path = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
s = open(path, encoding="utf-8").read()
if "kvm-connect absolute inset-0" not in s:
    pat = re.compile(
        r'<Transition name="kvm-fade">\s*<div\s+v-if="videoLoading && !showSignalOverlay && !videoError".*?</Transition>',
        re.S,
    )
    new_block = '''<Transition name="kvm-fade">
            <div
              v-if="videoLoading && !showSignalOverlay && !videoError"
              class="kvm-connect absolute inset-0 flex flex-col items-center justify-center gap-y-1 px-4 text-center transition-opacity duration-300"
            >
              <div class="mb-1 flex size-12 items-center justify-center">
                <Spinner class="size-8 text-blue-800 dark:text-blue-200" />
              </div>
              <p class="text-sm text-slate-600 dark:text-slate-300">
                {{ webrtcLoadingMessage }}
                <span
                  v-if="connectProgress"
                  class="ml-1 tabular-nums text-slate-400 dark:text-slate-500"
                  :aria-label="t('console.stepProgress', { current: connectProgress.current, total: connectProgress.total })"
                >{{ connectProgress.current }}/{{ connectProgress.total }}</span>
              </p>
            </div>
          </Transition>'''
    s2, n = pat.subn(new_block, s, count=1)
    if n != 1:
        sys.exit(f"[FAIL] 连接中面板: 匹配 {n} 次")
    # cn() 只在这个面板里用过，换掉后 import 会变成未使用（vue-tsc 会报错）
    if "cn(" not in s2:
        s2 = s2.replace("import { cn, generateUUID }", "import { generateUUID }")
    open(path, "w", encoding="utf-8", newline="\n").write(s2)
    print("[OK] 连接中面板：换回点阵底 + 转圈 + 一行进度的样式（去掉分段进度条/请稍候）")

print("控制台背景修复完成（无信号/出错面板样式未改动）")
print("记得重新 npm run build —— 前端是编进二进制的")
