"""诊断增强：暴露实际传输方式；延迟按最近窗口最小值计算。"""
import os, sys
ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
ROOT=ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"
path=os.path.join(ROOT,"web/src/composables/useH264Direct.ts")
s=open(path,encoding="utf-8").read()
if "transport: stats.value.transport" in s:
    print("[SKIP]"); sys.exit(0)
old="""    waitKeyframeDrops,"""
new="""    waitKeyframeDrops,
    transport: stats.value.transport,"""
if s.count(old)!=1:
    sys.exit(f"[FAIL] {s.count(old)}")
s=s.replace(old,new,1)
open(path,"w",encoding="utf-8",newline="\n").write(s)
print("[OK] transport in debug")
