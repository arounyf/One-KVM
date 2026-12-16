#!/usr/bin/env python3
"""撤销 ttyd shell/command 的收掉改动，恢复设置页和 PATCH 接口字段。"""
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
        "src/web/handlers/extensions.rs",
        [
            (
                "pub struct TtydConfigUpdate {\n"
                "    pub enabled: Option<bool>,\n"
                "}\n",
                "pub struct TtydConfigUpdate {\n"
                "    pub enabled: Option<bool>,\n"
                "    pub shell: Option<String>,\n"
                "    pub command: Option<Vec<String>>,\n"
                "}\n",
            ),
            (
                "            if let Some(enabled) = req.enabled {\n"
                "                ttyd.enabled = enabled;\n"
                "            }\n",
                "            if let Some(enabled) = req.enabled {\n"
                "                ttyd.enabled = enabled;\n"
                "            }\n"
                "            if let Some(ref shell) = req.shell {\n"
                "                ttyd.shell = shell.clone();\n"
                "            }\n"
                "            if let Some(ref command) = req.command {\n"
                "                ttyd.command = command.clone();\n"
                "            }\n",
            ),
        ],
    )

    patch(
        "web/src/views/SettingsView.vue",
        [
            (
                "  ttyd: { enabled: false },\n",
                "  ttyd: { enabled: false, shell: '/bin/bash', command: [] as string[] },\n",
            ),
            (
                "        extConfig.value.ttyd = {\n"
                "          enabled: ttyd.enabled,\n"
                "        }\n",
                "        extConfig.value.ttyd = {\n"
                "          enabled: ttyd.enabled,\n"
                "          shell: ttyd.shell,\n"
                "          command: ttyd.command ?? [],\n"
                "        }\n",
            ),
            (
                "                    <div class=\"settings-toggle flex items-center justify-between\">\n"
                "                      <Label>{{ t('extensions.autoStart') }}</Label>\n"
                "                      <Switch\n"
                "                        v-model=\"extConfig.ttyd.enabled\"\n"
                "                        :disabled=\"isExtRunning(extensions?.ttyd?.status)\"\n"
                "                      />\n"
                "                    </div>\n"
                "                  </div>\n",
                "                    <div class=\"settings-toggle flex items-center justify-between\">\n"
                "                      <Label>{{ t('extensions.autoStart') }}</Label>\n"
                "                      <Switch\n"
                "                        v-model=\"extConfig.ttyd.enabled\"\n"
                "                        :disabled=\"isExtRunning(extensions?.ttyd?.status)\"\n"
                "                      />\n"
                "                    </div>\n"
                "                    <div class=\"settings-field grid gap-2 sm:grid-cols-4 sm:items-center\">\n"
                "                      <Label class=\"sm:text-right\">{{ t('extensions.ttyd.shell') }}</Label>\n"
                "                      <Input\n"
                "                        v-model=\"extConfig.ttyd.shell\"\n"
                "                        class=\"sm:col-span-3\"\n"
                "                        :placeholder=\"isWindows ? 'cmd' : '/bin/bash'\"\n"
                "                        :disabled=\"isExtRunning(extensions?.ttyd?.status)\"\n"
                "                      />\n"
                "                    </div>\n"
                "                  </div>\n",
            ),
        ],
    )

    patch(
        "web/src/types/generated.ts",
        [
            (
                "export interface TtydConfigUpdate {\n"
                "\tenabled?: boolean;\n"
                "}\n",
                "export interface TtydConfigUpdate {\n"
                "\tenabled?: boolean;\n"
                "\tshell?: string;\n"
                "\tcommand?: string[];\n"
                "}\n",
            ),
        ],
    )

    print("已恢复 ttyd shell/command 设置")


if __name__ == "__main__":
    main()
