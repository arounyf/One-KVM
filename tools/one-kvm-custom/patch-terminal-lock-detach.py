#!/usr/bin/env python3
"""关闭 ttyd 弹窗时卸载 iframe：会话由 tmux 保活，同时触发 tmux 锁定。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "web/src/components/TerminalDialog.vue"
s = p.read_text(encoding="utf-8")

pairs = [
    ("import { ref, watch } from 'vue'\n", "import { ref } from 'vue'\n"),
    (
        "const started = ref(props.open)\n"
        "const terminalFrame = ref<HTMLIFrameElement | null>(null)\n"
        "watch(() => props.open, (open) => {\n"
        "  if (open) started.value = true\n"
        "})\n",
        "const terminalFrame = ref<HTMLIFrameElement | null>(null)\n",
    ),
    ("      force-mount\n", ""),
    (" data-[state=closed]:hidden", ""),
    ('          v-if="started"\n', '          v-if="props.open"\n'),
]

for old, new in pairs:
    count = s.count(old)
    if count != 1:
        sys.exit(f"[FAIL] matched {count} for {old[:60]!r}")
    s = s.replace(old, new, 1)

p.write_text(s, encoding="utf-8", newline="\n")
print("detach-on-close applied")
