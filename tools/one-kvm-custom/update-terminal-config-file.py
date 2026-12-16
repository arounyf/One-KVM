import json
import sqlite3

DB = "/etc/one-kvm/one-kvm.db"

conn = sqlite3.connect(DB)
row = conn.execute("SELECT value FROM config WHERE key='app_config'").fetchone()
cfg = json.loads(row[0])
# 只保留官方字段；命令由 ONE_KVM_TTYD_COMMAND_FILE 指向的 root-only 文件提供
cfg.setdefault("extensions", {})["ttyd"] = {
    "enabled": True,
    "shell": "/bin/login",
}
conn.execute(
    "UPDATE config SET value=? WHERE key='app_config'",
    (json.dumps(cfg, ensure_ascii=False),),
)
conn.commit()
print(json.dumps(cfg["extensions"]["ttyd"], ensure_ascii=False))
