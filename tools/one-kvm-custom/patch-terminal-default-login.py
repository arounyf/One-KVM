#!/usr/bin/env python3
"""默认 ttyd shell 改为 /bin/login；命令/文件无效时不启动 ttyd，只记日志。"""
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
        "src/extensions/software_linux.rs",
        [
            (
                "pub fn default_ttyd_shell() -> &'static str {\n"
                "    \"/bin/bash\"\n"
                "}\n",
                "pub fn default_ttyd_shell() -> &'static str {\n"
                "    \"/bin/login\"\n"
                "}\n",
            ),
        ],
    )

    patch(
        "src/extensions/manager.rs",
        [
            (
                "            ExtensionId::Ttyd => {\n"
                "                let c = &config.ttyd;\n"
                "\n"
                "                let mut args = Self::build_ttyd_listen_args().await?;\n"
                "\n"
                "                if let Some(command) = Self::ttyd_command_override() {\n"
                "                    args.extend(command);\n"
                "                } else {\n"
                "                    args.push(c.shell.clone());\n"
                "                }\n"
                "                args\n"
                "            }\n",
                "            ExtensionId::Ttyd => {\n"
                "                let c = &config.ttyd;\n"
                "\n"
                "                let mut args = Self::build_ttyd_listen_args().await?;\n"
                "                let command = match Self::ttyd_command_override()? {\n"
                "                    Some(command) => command,\n"
                "                    None => vec![c.shell.clone()],\n"
                "                };\n"
                "                if command.is_empty() || !Self::command_available(&command[0]) {\n"
                "                    let name = command.first().cloned().unwrap_or_default();\n"
                "                    let err = format!(\"ttyd command not found: {name}\");\n"
                "                    tracing::error!(\"{err}\");\n"
                "                    return Err(err);\n"
                "                }\n"
                "                args.extend(command);\n"
                "                args\n"
                "            }\n",
            ),
            (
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
                "    fn ttyd_command_override() -> Result<Option<Vec<String>>, String> {\n"
                "        let Some(path) = std::env::var_os(\"ONE_KVM_TTYD_COMMAND_FILE\") else {\n"
                "            return Ok(None);\n"
                "        };\n"
                "        let data = std::fs::read_to_string(&path).map_err(|e| {\n"
                "            let msg = format!(\n"
                "                \"failed to read ttyd command file {}: {e}\",\n"
                "                path.to_string_lossy()\n"
                "            );\n"
                "            tracing::error!(\"{msg}\");\n"
                "            msg\n"
                "        })?;\n"
                "        let command: Vec<String> = serde_json::from_str(&data).map_err(|e| {\n"
                "            let msg = format!(\n"
                "                \"failed to parse ttyd command file {}: {e}\",\n"
                "                path.to_string_lossy()\n"
                "            );\n"
                "            tracing::error!(\"{msg}\");\n"
                "            msg\n"
                "        })?;\n"
                "        if command.is_empty() {\n"
                "            let msg = format!(\n"
                "                \"ttyd command file {} is empty\",\n"
                "                path.to_string_lossy()\n"
                "            );\n"
                "            tracing::error!(\"{msg}\");\n"
                "            return Err(msg);\n"
                "        }\n"
                "        Ok(Some(command))\n"
                "    }\n"
                "\n"
                "    fn command_available(command: &str) -> bool {\n"
                "        if command.contains('/') {\n"
                "            return Path::new(command).exists();\n"
                "        }\n"
                "        std::env::var_os(\"PATH\")\n"
                "            .map(|paths| {\n"
                "                std::env::split_paths(&paths)\n"
                "                    .any(|dir| dir.join(command).exists())\n"
                "            })\n"
                "            .unwrap_or(false)\n"
                "    }\n",
            ),
        ],
    )

    print("默认 login + 不加载策略完成")


if __name__ == "__main__":
    main()
