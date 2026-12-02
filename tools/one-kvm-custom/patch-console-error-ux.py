#!/usr/bin/env python3
"""控制台里的"大黑框"遮罩统一改成我们的透明样式。

原有三处叠在画面上的遮罩，风格互不一致：

  1. 加载中（videoLoading）      → 已由 patch-console-ux.py 改成透明 + 蓝色转圈
  2. 连接失败（videoError）      → 上游 bg-black/85 全屏黑蒙版
  3. 信号/音频异常（signalOverlay）→ 上游 bg-black/80 + backdrop-blur 黑蒙版

本脚本处理 2 和 3：去掉黑底，文字改 slate 系（亮/暗色都配），
让点阵背景透出来，和加载面板保持同一套观感。

幂等：两块各自用 kvm-error / kvm-signal 做标记，哪块打过了就跳过哪块。

用法（构建机 6.12）：
    python3 tools/one-kvm-custom/patch-console-error-ux.py [仓库根目录]
打完必须 `cd web && npm run build` 再编二进制（rust-embed）。
"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else '/root/One-KVM'
PATH = f'{ROOT}/web/src/views/ConsoleView.vue'


def sub(s, old, new, what):
    n = s.count(old)
    if n != 1:
        sys.exit(f'[FAIL] {what}: 锚点匹配 {n} 次（需要 1 次），上游可能已改')
    return s.replace(old, new, 1)


s = open(PATH, encoding='utf-8').read()
touched = []

# ---------- 1) 连接失败遮罩 ----------
if 'kvm-error' not in s:
    s = sub(
        s,
        """            <div
              v-if="videoError && !videoLoading"
              class="absolute inset-0 flex flex-col items-center justify-center bg-black/85 text-white gap-4 transition-opacity duration-300 p-4"
            >""",
        """            <div
              v-if="videoError && !videoLoading"
              class="kvm-error absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center transition-opacity duration-300"
            >""",
        '连接失败遮罩 · 外层',
    )
    s = sub(
        s,
        '<MonitorOff class="size-10 sm:size-16 text-slate-400" />',
        '<MonitorOff class="size-10 sm:size-16 text-slate-400 dark:text-slate-500" />',
        '连接失败遮罩 · 图标',
    )
    s = sub(
        s,
        """              <div class="text-center max-w-md px-2">
                <p class="font-medium text-sm sm:text-lg mb-1 sm:mb-2">{{ t('console.connectionFailed') }}</p>
                <p class="text-xs sm:text-sm text-slate-300 mb-2 sm:mb-3">{{ t('console.connectionFailedDesc') }}</p>
                <div v-if="videoErrorMessage" class="bg-slate-800/60 rounded-lg p-3 text-left">
                  <p class="text-xs text-slate-400 mb-1">{{ t('console.errorDetails') }}:</p>
                  <p class="text-sm text-slate-300 font-mono break-all">{{ videoErrorMessage }}</p>
                </div>
              </div>""",
        """              <div class="max-w-md px-2">
                <p class="font-medium text-sm sm:text-lg mb-1 sm:mb-2 text-slate-700 dark:text-slate-200">{{ t('console.connectionFailed') }}</p>
                <p class="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mb-2 sm:mb-3">{{ t('console.connectionFailedDesc') }}</p>
                <div v-if="videoErrorMessage" class="rounded-lg border border-slate-900/10 bg-slate-900/5 p-3 text-left dark:border-white/10 dark:bg-white/10">
                  <p class="text-xs text-slate-500 dark:text-slate-400 mb-1">{{ t('console.errorDetails') }}:</p>
                  <p class="text-sm text-slate-600 dark:text-slate-300 font-mono break-all">{{ videoErrorMessage }}</p>
                </div>
              </div>""",
        '连接失败遮罩 · 内容',
    )
    touched.append('连接失败遮罩')

# ---------- 2) 信号 / 音频异常遮罩 ----------
if 'kvm-signal' not in s:
    s = sub(
        s,
        """              class="absolute inset-0 flex flex-col items-center justify-center gap-3 p-4 transition-opacity duration-300 pointer-events-none"
              :class="{
                'bg-black/80 backdrop-blur-sm': signalOverlayInfo.tone === 'error',
                'bg-black/70 backdrop-blur-sm': signalOverlayInfo.tone !== 'error',
              }"
            >""",
        """              class="kvm-signal absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center transition-opacity duration-300 pointer-events-none"
            >""",
        '信号遮罩 · 外层去黑底',
    )
    s = sub(
        s,
        """                  'text-slate-200': signalOverlayInfo.tone === 'info',
                  'text-red-300': signalOverlayInfo.tone === 'error',""",
        """                  'text-slate-400 dark:text-slate-500': signalOverlayInfo.tone === 'info',
                  'text-red-400 dark:text-red-300': signalOverlayInfo.tone === 'error',""",
        '信号遮罩 · 图标颜色',
    )
    s = sub(
        s,
        'class="font-semibold text-sm sm:text-lg text-white"',
        'class="font-semibold text-sm sm:text-lg text-slate-700 dark:text-slate-200"',
        '信号遮罩 · 标题',
    )
    s = sub(
        s,
        """                    'text-slate-200/80': signalOverlayInfo.tone === 'info',
                    'text-red-100/80': signalOverlayInfo.tone === 'error',""",
        """                    'text-slate-500 dark:text-slate-400': signalOverlayInfo.tone === 'info',
                    'text-red-500/90 dark:text-red-300/90': signalOverlayInfo.tone === 'error',""",
        '信号遮罩 · 说明文字',
    )
    s = sub(
        s,
        'class="text-[11px] sm:text-xs mt-2 text-white/50"',
        'class="text-[11px] sm:text-xs mt-2 text-slate-400 dark:text-slate-500"',
        '信号遮罩 · 提示文字',
    )
    touched.append('信号/音频异常遮罩')

if touched:
    open(PATH, 'w', encoding='utf-8', newline='\n').write(s)
    print('[OK] 已改:', '、'.join(touched))
    print('     记得 cd web && npm run build 再编二进制')
else:
    print('[SKIP] 两处遮罩都已打过补丁')
