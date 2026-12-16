"""一次性脚本：把已经打过的“底包版本/状态”补丁退回到干净状态。

只在 /root/Repositories/opensource/One-KVM（已经应用过旧版 patch-base-status.py）上跑一次；
随后运行新版 patch-base-status.py 安装“只读内核版本 + 构建日期”的实现。

不做构建。
"""
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"


def read(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def write(rel, text):
    open(os.path.join(ROOT, rel), "w", encoding="utf-8", newline="\n").write(text)


def cut(text, start, end, rel):
    i = text.index(start)
    j = text.index(end, i)
    print(f"[CUT] {rel}: {start[:50]!r} .. {end[:50]!r}")
    return text[:i] + text[j:]


# ---------------------------------------------------------------- Rust

rel = "src/update/mod.rs"
mod = read(rel)
if "pub struct BaseManifest {" in mod:
    mod = cut(
        mod,
        "#[derive(Debug, Clone, Deserialize)]\npub struct BaseManifest {",
        "pub struct UpdateService {",
        rel,
    )
    mod = cut(
        mod,
        "    pub async fn base_status(&self)",
        "    pub async fn status(&self) -> UpdateStatusResponse {",
        rel,
    )
    mod = cut(
        mod,
        "fn read_local_base_manifest()",
        "fn parse_version(input: &str)",
        rel,
    )
    mod = mod.replace(
        "use std::sync::Arc;\nuse std::time::{Duration, Instant};",
        "use std::sync::Arc;",
    )
    mod = mod.replace("    base_cache: RwLock<Option<(Instant, BaseManifest)>>,\n", "")
    mod = mod.replace("            base_cache: RwLock::new(None),\n", "")
    write(rel, mod)
else:
    print(f"[SKIP] {rel} (already simplified)")

# ---------------------------------------------------------------- 前端 API

rel = "web/src/api/index.ts"
api = read(rel)
if "BaseImageStatus" in api:
    api = cut(api, "export type BaseImageState", "export const updateApi = {", rel)
    api = api.replace("\n  base: () => request<BaseImageStatus>('/update/base'),", "")
    write(rel, api)
else:
    print(f"[SKIP] {rel}")

# ---------------------------------------------------------------- AboutSystemCards

rel = "web/src/components/AboutSystemCards.vue"
vue = read(rel)
if "BaseImageStatus" in vue:
    vue = vue.replace(
        "import { updateApi, type BaseImageStatus } from '@/api'",
        "import { updateApi } from '@/api'",
    )
    vue = vue.replace("const baseStatus = ref<BaseImageStatus | null>(null)\n", "")
    vue = vue.replace(
        """    try {
      baseStatus.value = await updateApi.base()
    } catch {
      baseStatus.value = null
    }
""",
        "",
    )
    vue = cut(vue, "function baseStatusText(): string {", "const isBeta = computed", rel)
    i = vue.index("  [\n    t('settingsUi.baseCurrent'),")
    j = vue.index("  [t('settingsUi.baseStatus'), baseStatusText()],", i)
    j = vue.index("\n", j) + 1
    vue = vue[:i] + vue[j:]
    write(rel, vue)
else:
    print(f"[SKIP] {rel}")

# ---------------------------------------------------------------- i18n

for rel, start, end in [
    (
        "web/src/i18n/zh-CN.ts",
        "    baseImage: '底包',",
        "    baseOutdatedHint: '底包需要手动刷写，应用层升级不会更新内核和 DTB。',\n",
    ),
    (
        "web/src/i18n/en-US.ts",
        "    baseImage: 'Base Image',",
        "    baseOutdatedHint: 'Base images must be flashed manually; app upgrades do not update the kernel or DTB.',\n",
    ),
]:
    text = read(rel)
    if start in text:
        text = cut(text, start, end, rel)
        write(rel, text)
    else:
        print(f"[SKIP] {rel}")

# settings-ui.ts 里旧补丁留下的 base* 键（中英文），按行整体删掉
rel = "web/src/i18n/settings-ui.ts"
text = read(rel)
lines = [
    line
    for line in text.splitlines(keepends=True)
    if not re.match(r"\s*base(Current|Latest|Status|UpToDate|Outdated|Unknown|Offline):", line)
]
if len(lines) != len(text.splitlines(keepends=True)):
    write(rel, "".join(lines))
    print(f"[CUT] {rel}: base* keys")
else:
    print(f"[SKIP] {rel}")

print("旧底包补丁已退回，可以运行新版 patch-base-status.py")
