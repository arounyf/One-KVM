#!/usr/bin/env python3
"""ttyd 命令改由 ONE_KVM_TTYD_COMMAND_FILE 指向的 JSON 文件提供。

- TtydConfig 删除自定义 command 字段，保持与官方数据库兼容
- manager 优先读环境变量指向的 JSON 数组，失败/缺失回落到 shell
- 部署脚本写 /etc/one-kvm/ttyd-command.json + systemd drop-in
"""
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
        "src/extensions/types.rs",
        [
            (
                "pub struct TtydConfig {\n"
                "    pub enabled: bool,\n"
                "    pub shell: String,\n"
                "    /// ttyd 的完整命令（含参数）；为空时只启动 shell\n"
                "    #[serde(skip_serializing_if = \"Vec::is_empty\")]\n"
                "    pub command: Vec<String>,\n"
                "}\n",
                "pub struct TtydConfig {\n"
                "    pub enabled: bool,\n"
                "    pub shell: String,\n"
                "}\n",
            ),
            (
                "            enabled: false,\n"
                "            shell: software::default_ttyd_shell().to_string(),\n"
                "            command: Vec::new(),\n"
                "        }\n",
                "            enabled: false,\n"
                "            shell: software::default_ttyd_shell().to_string(),\n"
                "        }\n",
            ),
        ],
    )

    patch(
        "src/extensions/manager.rs",
        [
            (
                "                if c.command.is_empty() {\n"
                "                    args.push(c.shell.clone());\n"
                "                } else {\n"
                "                    args.extend(c.command.iter().cloned());\n"
                "                }\n"
                "                args\n",
                "                if let Some(command) = Self::ttyd_command_override() {\n"
                "                    args.extend(command);\n"
                "                } else {\n"
                "                    args.push(c.shell.clone());\n"
                "                }\n"
                "                args\n",
            ),
            (
                "    fn path_to_arg(path: &Path) -> String {\n"
                "        path.to_string_lossy().to_string()\n"
                "    }\n",
                "    fn path_to_arg(path: &Path) -> String {\n"
                "        path.to_string_lossy().to_string()\n"
                "    }\n"
                "\n"
                "    /// 系统层覆盖：drop-in 设置 ONE_KVM_TTYD_COMMAND_FILE 指向 JSON 字符串数组。\n"
                "    /// 不写数据库，官方 one-kvm 切回来时不会因为多余字段报错。\n"
                "    fn ttyd_command_override() -> Option<Vec<String>> {\n"
                "        let path = std::env::var_os(\"ONE_KVM_TTYD_COMMAND_FILE\")?;\n"
                "        match std::fs::read_to_string(&path) {\n"
                "            Ok(data) => match serde_json::from_str::<Vec<String>>(&data) {\n"
                "                Ok(command) if !command.is_empty() => Some(command),\n"
                "                Ok(_) => None,\n"
                "                Err(e) => {\n"
                "                    tracing::warn!(\n"
                "                        \"failed to parse ttyd command file {}: {}\",\n"
                "                        path.to_string_lossy(),\n"
                "                        e\n"
                "                    );\n"
                "                    None\n"
                "                }\n"
                "            },\n"
                "            Err(e) => {\n"
                "                tracing::warn!(\n"
                "                    \"failed to read ttyd command file {}: {}\",\n"
                "                    path.to_string_lossy(),\n"
                "                    e\n"
                "                );\n"
                "                None\n"
                "            }\n"
                "        }\n"
                "    }\n",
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
                "\tcommand: string[];\n"
                "}\n",
                "export interface TtydConfig {\n"
                "\tenabled: boolean;\n"
                "\tshell: string;\n"
                "}\n",
            ),
        ],
    )

    print("ttyd command file 后端改动完成")


if __name__ == "__main__":
    main()
