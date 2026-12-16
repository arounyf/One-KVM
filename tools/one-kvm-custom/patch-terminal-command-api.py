#!/usr/bin/env python3
"""A-：ttyd 启动命令数组 + POST /api/terminal/reset。

- TtydConfig 增加 command: Vec<String>（空则回退 shell）
- manager 使用 command 作为 ttyd 的 <command> [args...]
- 新增 reset 接口，杀 one-kvm tmux 会话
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
                "}\n",
                "pub struct TtydConfig {\n"
                "    pub enabled: bool,\n"
                "    pub shell: String,\n"
                "    /// ttyd 的完整命令（含参数）；为空时只启动 shell\n"
                "    #[serde(skip_serializing_if = \"Vec::is_empty\")]\n"
                "    pub command: Vec<String>,\n"
                "}\n",
            ),
            (
                "            enabled: false,\n"
                "            shell: software::default_ttyd_shell().to_string(),\n"
                "        }\n",
                "            enabled: false,\n"
                "            shell: software::default_ttyd_shell().to_string(),\n"
                "            command: Vec::new(),\n"
                "        }\n",
            ),
        ],
    )

    patch(
        "src/extensions/manager.rs",
        [
            (
                "                let mut args = Self::build_ttyd_listen_args().await?;\n"
                "\n"
                "                args.push(c.shell.clone());\n"
                "                args\n",
                "                let mut args = Self::build_ttyd_listen_args().await?;\n"
                "\n"
                "                if c.command.is_empty() {\n"
                "                    args.push(c.shell.clone());\n"
                "                } else {\n"
                "                    args.extend(c.command.iter().cloned());\n"
                "                }\n"
                "                args\n",
            ),
        ],
    )

    patch(
        "src/web/handlers/extensions.rs",
        [
            (
                "pub struct TtydConfigUpdate {\n"
                "    pub enabled: Option<bool>,\n"
                "    pub shell: Option<String>,\n"
                "}\n",
                "pub struct TtydConfigUpdate {\n"
                "    pub enabled: Option<bool>,\n"
                "    pub shell: Option<String>,\n"
                "    pub command: Option<Vec<String>>,\n"
                "}\n",
            ),
            (
                "            if let Some(ref shell) = req.shell {\n"
                "                ttyd.shell = shell.clone();\n"
                "            }\n",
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
        "src/web/routes.rs",
        [
            (
                "        .route(\"/terminal/ws\", get(handlers::terminal::terminal_ws))\n"
                "        .route(\"/terminal/{*path}\", get(handlers::terminal::terminal_proxy));\n",
                "        .route(\"/terminal/ws\", get(handlers::terminal::terminal_ws))\n"
                "        .route(\"/terminal/reset\", post(handlers::terminal::terminal_reset))\n"
                "        .route(\"/terminal/{*path}\", get(handlers::terminal::terminal_proxy));\n",
            ),
        ],
    )

    patch(
        "src/web/handlers/terminal.rs",
        [
            (
                "    http::{Request, StatusCode},\n"
                "    response::Response,\n",
                "    http::{Request, StatusCode},\n"
                "    response::Response,\n"
                "    Json,\n",
            ),
            (
                "use crate::state::AppState;\n",
                "use crate::state::AppState;\n"
                "use serde_json::{json, Value};\n",
            ),
            (
                "pub async fn terminal_index(\n",
                "pub async fn terminal_reset() -> Result<Json<Value>, AppError> {\n"
                "    // 会话名与 extensions.ttyd.command 约定一致；不存在时忽略错误\n"
                "    let _ = tokio::process::Command::new(\"tmux\")\n"
                "        .args([\"kill-session\", \"-t\", \"one-kvm\"])\n"
                "        .status()\n"
                "        .await;\n"
                "    Ok(Json(json!({ \"success\": true })))\n"
                "}\n"
                "\n"
                "pub async fn terminal_index(\n",
            ),
        ],
    )

    print("A- 后端改动完成")


if __name__ == "__main__":
    main()
