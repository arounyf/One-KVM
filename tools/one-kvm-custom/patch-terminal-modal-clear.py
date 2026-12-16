#!/usr/bin/env python3
"""ttyd：强制直角 + 标题栏加“清空终端”按钮（配合 tmux 持久会话）。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:100]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


def main():
    patch(
        "web/src/components/TerminalDialog.vue",
        [
            (
                "import { ExternalLink, Terminal, X } from 'lucide-vue-next'\n",
                "import { ExternalLink, Terminal, Trash2, X } from 'lucide-vue-next'\n",
            ),
            (
                "const started = ref(props.open)\n",
                "const started = ref(props.open)\n"
                "const terminalFrame = ref<HTMLIFrameElement | null>(null)\n",
            ),
            (
                "watch(() => props.open, (open) => {\n"
                "  if (open) started.value = true\n"
                "})\n",
                "watch(() => props.open, (open) => {\n"
                "  if (open) started.value = true\n"
                "})\n"
                "\n"
                "function clearTerminal() {\n"
                "  if (!window.confirm(t('extensions.ttyd.clearConfirm'))) return\n"
                "  const frame = terminalFrame.value\n"
                "  try {\n"
                "    const win = frame?.contentWindow as (Window & {\n"
                "      term?: { input?: (data: string) => void; paste?: (data: string) => void }\n"
                "    }) | null\n"
                "    const term = win?.term\n"
                "    if (term?.input) {\n"
                "      term.input('\\x03')\n"
                "      term.input('tmux kill-session -t one-kvm\\r')\n"
                "    } else if (term?.paste) {\n"
                "      term.paste('\\x03')\n"
                "      term.paste('tmux kill-session -t one-kvm\\r')\n"
                "    }\n"
                "  } catch {\n"
                "    // 同源 iframe 正常可访问；失败时只重载，不影响弹窗\n"
                "  }\n"
                "  window.setTimeout(() => {\n"
                "    try {\n"
                "      frame?.contentWindow?.location.reload()\n"
                "    } catch {\n"
                "      if (frame) frame.src = frame.src\n"
                "    }\n"
                "  }, 500)\n"
                "}\n",
            ),
            (
                '      style="max-width: min(92vw, 64rem)"\n',
                '      style="border-radius: 0; max-width: min(92vw, 64rem)"\n',
            ),
            (
                "          <div class=\"flex items-center gap-1 shrink-0\">\n"
                "            <Button\n"
                "              variant=\"ghost\"\n"
                "              size=\"icon-sm\"\n"
                "              @click=\"openTerminalInNewTab\"\n",
                "          <div class=\"flex items-center gap-1 shrink-0\">\n"
                "            <Button\n"
                "              variant=\"ghost\"\n"
                "              size=\"icon-sm\"\n"
                "              @click=\"clearTerminal\"\n"
                "              :aria-label=\"t('extensions.ttyd.clear')\"\n"
                "              :title=\"t('extensions.ttyd.clear')\"\n"
                "            >\n"
                "              <Trash2 class=\"size-3.5\" />\n"
                "            </Button>\n"
                "            <Button\n"
                "              variant=\"ghost\"\n"
                "              size=\"icon-sm\"\n"
                "              @click=\"openTerminalInNewTab\"\n",
            ),
            (
                "        <iframe\n"
                "          v-if=\"started\"\n"
                "          :src=\"terminalSrc\"\n",
                "        <iframe\n"
                "          v-if=\"started\"\n"
                "          ref=\"terminalFrame\"\n"
                "          :src=\"terminalSrc\"\n",
            ),
        ],
    )

    patch(
        "web/src/i18n/zh-CN.ts",
        [(
            "      openInNewTab: '在新标签页打开',\n",
            "      openInNewTab: '在新标签页打开',\n"
            "      clear: '清空终端',\n"
            "      clearConfirm: '确定清空终端？正在运行的任务会被终止。',\n",
        )],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [(
            "      openInNewTab: 'Open in New Tab',\n",
            "      openInNewTab: 'Open in New Tab',\n"
            "      clear: 'Clear Terminal',\n"
            "      clearConfirm: 'Clear the terminal? Running tasks will be terminated.',\n",
        )],
    )

    print("ttyd 直角 + 清空按钮完成")


if __name__ == "__main__":
    main()
