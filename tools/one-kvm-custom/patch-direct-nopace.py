"""关闭生产 pacing（实验台证明低于实际速率的 pacing 会导致灾难性积压）。

- NACK 不再启用 pacing，pacer 始终直接排空（2ms 一批，不做速率限制）
- FEC 仍按需：NACK 后 5 秒内启用
- 客户端：有 FEC 校验片的帧等 60ms 再 NACK，避免和校验片赛跑

用法：
    python3 tools/one-kvm-custom/patch-direct-nopace.py [仓库根目录]
"""
import os, sys
ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
ROOT=ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

def patch(rel, pairs, marker):
    path=os.path.join(ROOT,rel); s=open(path,encoding="utf-8").read()
    if marker in s: print(f"[SKIP] {rel}"); return
    for old,new in pairs:
        n=s.count(old)
        if n!=1: sys.exit(f"[FAIL] {rel}: {n} -> {old[:70]!r}")
        s=s.replace(old,new,1)
    open(path,"w",encoding="utf-8",newline="\n").write(s); print(f"[OK] {rel}")

patch("src/web/wt_video.rs", [
    (
        """                                        last_nack_ms.store(
                                            crate::utils::clock::elapsed_ms() as u64,
                                            Ordering::Relaxed,
                                        );
                                        pacing_active.store(true, Ordering::Relaxed);""",
        """                                        last_nack_ms.store(
                                            crate::utils::clock::elapsed_ms() as u64,
                                            Ordering::Relaxed,
                                        );
                                        // 不启用 pacing：实验台证明低于实际速率的 pacing 会积压
                                        pacing_active.store(false, Ordering::Relaxed);""",
    ),
], marker="不启用 pacing")

patch("web/src/composables/useH264Direct.ts", [
    (
        """      if (age > NACK_FIRST_MS && entry.nacks < MAX_NACK_ATTEMPTS) {""",
        """      const firstNackMs = entry.parities.size > 0 ? 60 : NACK_FIRST_MS
      if (age > firstNackMs && entry.nacks < MAX_NACK_ATTEMPTS) {""",
    ),
], marker="firstNackMs")

print("关闭 pacing 补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
