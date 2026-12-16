import json
import sqlite3

DB = "/etc/one-kvm/one-kvm.db"

conn = sqlite3.connect(DB)
row = conn.execute("SELECT value FROM config WHERE key='app_config'").fetchone()
cfg = json.loads(row[0])
cfg.setdefault("extensions", {})["ttyd"] = {
    "enabled": True,
    "shell": "/bin/login",
    "command": [
        "tmux",
        "-f",
        "/etc/one-kvm-tmux.conf",
        "new",
        "-A",
        "-s",
        "one-kvm",
        "/bin/login",
    ],
}
conn.execute(
    "UPDATE config SET value=? WHERE key='app_config'",
    (json.dumps(cfg, ensure_ascii=False),),
)
conn.commit()
print(json.dumps(cfg["extensions"]["ttyd"], ensure_ascii=False))
