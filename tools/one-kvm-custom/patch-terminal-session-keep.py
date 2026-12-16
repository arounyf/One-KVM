#!/usr/bin/env python3
"""ttyd 弹窗关闭后保留 iframe/会话，下次打开继续原来的任务。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "web/src/components/TerminalDialog.vue"
s = p.read_text(encoding="utf-8")

pairs = [
    (
        "import { useI18n } from 'vue-i18n'\n",
        "import { ref, watch } from 'vue'\n"
        "import { useI18n } from 'vue-i18n'\n",
    ),
    (
        "const { t } = useI18n()\n",
        "const { t } = useI18n()\n"
        "\n"
        "// 首次打开后保持 iframe 挂载：关闭弹窗不断开会话，下次打开继续原任务\n"
        "const started = ref(props.open)\n"
        "watch(() => props.open, (open) => {\n"
        "  if (open) started.value = true\n"
        "})\n",
    ),
    (
        "      :show-close-button=\"false\"\n"
        "      class=\"w-[92vw] h-[80dvh] max-h-[720px] rounded-none p-0 flex flex-col gap-0 overflow-hidden\"\n",
        "      :show-close-button=\"false\"\n"
        "      force-mount\n"
        "      class=\"w-[92vw] h-[80dvh] max-h-[720px] rounded-none p-0 flex flex-col gap-0 overflow-hidden data-[state=closed]:hidden\"\n",
    ),
    (
        "        <iframe\n"
        "          v-if=\"props.open\"\n"
        "          :src=\"terminalSrc\"\n"
        "          :style=\"{ backgroundColor: terminalBackground }\"\n"
        "          class=\"block w-full h-full border-0\"\n",
        "        <iframe\n"
        "          v-if=\"started\"\n"
        "          :src=\"terminalSrc\"\n"
        "          :style=\"{ backgroundColor: terminalBackground }\"\n"
        "          class=\"block w-full h-full border-0\"\n",
    ),
]

for old, new in pairs:
    count = s.count(old)
    if count != 1:
        sys.exit(f"[FAIL] matched {count} for {old[:70]!r}")
    s = s.replace(old, new, 1)

p.write_text(s, encoding="utf-8", newline="\n")
print("ttyd 会话保持完成")
