#!/usr/bin/env python3
"""A- 前端：清空按钮走 /api/terminal/reset；设置页保留 command 字段。"""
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
                "async function clearTerminal() {\n"
                "  if (!window.confirm(t('extensions.ttyd.clearConfirm'))) return\n"
                "  try {\n"
                "    await fetch('/api/terminal/reset', {\n"
                "      method: 'POST',\n"
                "      credentials: 'same-origin',\n"
                "      headers: { 'Content-Type': 'application/json' },\n"
                "    })\n"
                "  } catch {\n"
                "    // 接口失败时仍然重载，避免弹窗卡住\n"
                "  }\n"
                "  const frame = terminalFrame.value\n"
                "  window.setTimeout(() => {\n"
                "    try {\n"
                "      frame?.contentWindow?.location.reload()\n"
                "    } catch {\n"
                "      if (frame) frame.src = frame.src\n"
                "    }\n"
                "  }, 300)\n"
                "}\n",
            ),
        ],
    )

    patch(
        "web/src/views/SettingsView.vue",
        [
            (
                "  ttyd: { enabled: false, shell: '/bin/bash' },\n",
                "  ttyd: { enabled: false, shell: '/bin/bash', command: [] as string[] },\n",
            ),
            (
                "        extConfig.value.ttyd = {\n"
                "          enabled: ttyd.enabled,\n"
                "          shell: ttyd.shell,\n"
                "        }\n",
                "        extConfig.value.ttyd = {\n"
                "          enabled: ttyd.enabled,\n"
                "          shell: ttyd.shell,\n"
                "          command: ttyd.command ?? [],\n"
                "        }\n",
            ),
        ],
    )

    patch(
        "web/src/types/generated.ts",
        [
            (
                "export interface TtydConfig {\n"
                "\tenabled: boolean;\n"
                "\tshell: string;\n"
                "}\n",
                "export interface TtydConfig {\n"
                "\tenabled: boolean;\n"
                "\tshell: string;\n"
                "\tcommand: string[];\n"
                "}\n",
            ),
            (
                "export interface TtydConfigUpdate {\n"
                "\tenabled?: boolean;\n"
                "\tshell?: string;\n"
                "}\n",
                "export interface TtydConfigUpdate {\n"
                "\tenabled?: boolean;\n"
                "\tshell?: string;\n"
                "\tcommand?: string[];\n"
                "}\n",
            ),
        ],
    )

    print("A- 前端改动完成")


if __name__ == "__main__":
    main()
