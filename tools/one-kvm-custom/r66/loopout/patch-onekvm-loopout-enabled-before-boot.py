#!/usr/bin/env python3
"""修复开机自启时序：RuntimeBuilder 里的启动重试任务可能先于 main 的
`loopout::set_enabled` 执行，于是 start() 看到环出未启用、什么都没做却返回
Ok，重试任务误以为成功而退出。在建任务前先置位。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}: {marker}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/runtime/builder.rs", [
    (
        """        if config.video.loop_out_enabled {
            let sm = stream_manager.clone();""",
        """        if config.video.loop_out_enabled {
            // 必须先置位：重试任务可能立刻执行，此时 main 里的 set_enabled 还没跑。
            crate::video::loopout::set_enabled(true);
            let sm = stream_manager.clone();""",
    ),
], marker="必须先置位")

print("done")
