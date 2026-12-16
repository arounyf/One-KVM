"""WebRTC 两种模式各保持自己的原生行为。

- WebRTC（原生）：不再识别私有/overlay 网段，始终按配置使用 STUN/TURN；
  是否走中继由 TURN 配置决定（想强制直连就清空 TURN 或选 host-only）
- WebRTC host-only：只收集 host 候选，不请求 STUN/TURN，offer 带 host_only
- auto：等同于原生 WebRTC，不再按访问地址自动切 host-only
- 标签统一英文：WebRTC host-only / Direct H.264

用法：
    python3 tools/one-kvm-custom/patch-host-mode-semantics.py [仓库根目录]
"""
import os
import re
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

MARKER = "host-only mode: no STUN/TURN"


def replace(path, pattern, repl, label, flags=0):
    s = open(path, encoding="utf-8").read()
    new, n = re.subn(pattern, repl, s, count=1, flags=flags)
    if n == 0:
        sys.exit(f"[FAIL] {label}: pattern not found")
    open(path, "w", encoding="utf-8", newline="\n").write(new)
    print(f"[OK] {label}")


# ---------- useWebRTC.ts ----------
wt = os.path.join(ROOT, "web/src/composables/useWebRTC.ts")
s = open(wt, encoding="utf-8").read()

if MARKER in s:
    print("[SKIP] useWebRTC.ts（已打过）")
else:
    # 删掉 isNativeWebRtcTransport 和 isPrivateOrOverlayHost
    s, n1 = re.subn(
        r"\nfunction isNativeWebRtcTransport\(\): boolean \{.*?\n\}\n",
        "\n",
        s,
        count=1,
        flags=re.S,
    )
    s, n2 = re.subn(
        r"\nfunction isPrivateOrOverlayHost\(\): boolean \{.*?\n\}\n",
        "\n",
        s,
        count=1,
        flags=re.S,
    )
    if n1 != 1 or n2 != 1:
        sys.exit(f"[FAIL] 删除 host 判断函数失败: native={n1} private={n2}")

    # fetchIceServers：只有 host-only 才跳过 ICE 服务器
    s, n3 = re.subn(
        r"async function fetchIceServers\(\): Promise<RTCIceServer\[\]> \{.*?\n  \}\n\n  try \{",
        """async function fetchIceServers(): Promise<RTCIceServer[]> {
  // host-only：只用 host 候选，不请求 STUN/TURN
  if (isHostOnlyTransport()) {
    allowMdnsHostCandidates = false
    console.log('[WebRTC] host-only mode: no STUN/TURN')
    return []
  }

  try {""",
        s,
        count=1,
        flags=re.S,
    )
    if n3 != 1:
        sys.exit("[FAIL] fetchIceServers 替换失败")

    # offer：host_only 只由显式 host-only 模式决定
    s, n4 = re.subn(
        r"      const hostOnly = isHostOnlyTransport\(\)\n"
        r"        \|\| \(isPrivateOrOverlayHost\(\) && !isNativeWebRtcTransport\(\)\)",
        "      const hostOnly = isHostOnlyTransport()",
        s,
        count=1,
    )
    if n4 != 1:
        sys.exit("[FAIL] offer hostOnly 替换失败")

    open(wt, "w", encoding="utf-8", newline="\n").write(s)
    print("[OK] useWebRTC.ts")


# ---------- VideoConfigPopover.vue ----------
vp = os.path.join(ROOT, "web/src/components/VideoConfigPopover.vue")
v = open(vp, encoding="utf-8").read()
if "isPrivateOrOverlayHost" not in v:
    print("[SKIP] VideoConfigPopover.vue（已打过）")
else:
    v = v.replace(
        "import { isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
        "import { isWebCodecsAvailable } from '@/composables/useH264Direct'",
        1,
    )
    v, n = re.subn(
        r"  if \(transport === 'auto' && isPrivateOrOverlayHost\(\)\) return 'host'\n(?:  //[^\n]*\n)?",
        "",
        v,
        count=1,
    )
    if n != 1:
        sys.exit("[FAIL] VideoConfigPopover displayMode 替换失败")
    open(vp, "w", encoding="utf-8", newline="\n").write(v)
    print("[OK] VideoConfigPopover.vue")


# ---------- 去掉 auto 传输值：默认就是原生 WebRTC ----------
cv = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
c = open(cv, encoding="utf-8").read()
if "directTransport = ref<'h264' | 'webrtc' | 'host'>" in c:
    print("[SKIP] ConsoleView.vue（已去掉 auto）")
else:
    c, n = re.subn(
        r"// auto:[^\n]*\n"
        r"const directTransport = ref<'auto' \| 'h264' \| 'webrtc' \| 'host'>\(.*?\n\)",
        """const storedTransport = typeof localStorage !== 'undefined'
  ? localStorage.getItem('videoTransport')
  : null
// 只有显式选择 h264/host 才偏离原生 WebRTC；旧值 auto 归一为 webrtc
const directTransport = ref<'h264' | 'webrtc' | 'host'>(
  storedTransport === 'h264' || storedTransport === 'host' ? storedTransport : 'webrtc',
)""",
        c,
        count=1,
        flags=re.S,
    )
    if n != 1:
        sys.exit("[FAIL] ConsoleView directTransport 替换失败")
    c = c.replace(
        "async function handleTransportChange(value: 'auto' | 'h264' | 'webrtc' | 'host') {",
        "async function handleTransportChange(value: 'h264' | 'webrtc' | 'host') {",
        1,
    )
    open(cv, "w", encoding="utf-8", newline="\n").write(c)
    print("[OK] ConsoleView.vue（去掉 auto）")

ab = os.path.join(ROOT, "web/src/components/ActionBar.vue")
a = open(ab, encoding="utf-8").read()
if "'auto' | 'h264' | 'webrtc' | 'host'" not in a:
    print("[SKIP] ActionBar.vue（已去掉 auto）")
else:
    a = a.replace(
        "  transport?: 'auto' | 'h264' | 'webrtc' | 'host'",
        "  transport?: 'h264' | 'webrtc' | 'host'",
        1,
    )
    a = a.replace(
        "  (e: 'update:transport', mode: 'auto' | 'h264' | 'webrtc' | 'host'): void",
        "  (e: 'update:transport', mode: 'h264' | 'webrtc' | 'host'): void",
        1,
    )
    a = a.replace(":transport=\"props.transport || 'auto'\"", ":transport=\"props.transport || 'webrtc'\"", 1)
    open(ab, "w", encoding="utf-8", newline="\n").write(a)
    print("[OK] ActionBar.vue（去掉 auto）")

vp2 = os.path.join(ROOT, "web/src/components/VideoConfigPopover.vue")
v2 = open(vp2, encoding="utf-8").read()
if "'auto' | 'h264' | 'webrtc' | 'host'" not in v2:
    print("[SKIP] VideoConfigPopover.vue（已去掉 auto）")
else:
    v2 = v2.replace(
        "  transport?: 'auto' | 'h264' | 'webrtc' | 'host'",
        "  transport?: 'h264' | 'webrtc' | 'host'",
        1,
    )
    v2 = v2.replace(
        "  (e: 'update:transport', value: 'auto' | 'h264' | 'webrtc' | 'host'): void",
        "  (e: 'update:transport', value: 'h264' | 'webrtc' | 'host'): void",
        1,
    )
    v2 = v2.replace("const transport = props.transport ?? 'auto'", "const transport = props.transport ?? 'webrtc'", 1)
    v2 = v2.replace("    emit('update:transport', 'auto')", "    emit('update:transport', 'webrtc')", 1)
    open(vp2, "w", encoding="utf-8", newline="\n").write(v2)
    print("[OK] VideoConfigPopover.vue（去掉 auto）")


# ---------- i18n 标签（统一英文） ----------
for rel in ("web/src/i18n/zh-CN.ts", "web/src/i18n/en-US.ts"):
    p = os.path.join(ROOT, rel)
    t = open(p, encoding="utf-8").read()
    t, a = re.subn(
        r"^(\s*)?modeWebrtcDirect: '[^']*'",
        lambda m: f"{m.group(1) or ''}modeWebrtcDirect: 'WebRTC host-only'",
        t,
        count=1,
        flags=re.M,
    )
    t, b = re.subn(
        r"^(\s*)?modeDirect: '[^']*'",
        lambda m: f"{m.group(1) or ''}modeDirect: 'Direct H.264'",
        t,
        count=1,
        flags=re.M,
    )
    if a != 1 or b != 1:
        sys.exit(f"[FAIL] {rel} 标签替换失败: webrtcDirect={a} direct={b}")
    open(p, "w", encoding="utf-8", newline="\n").write(t)
    print(f"[OK] {rel}")

# ---------- 旧 localStorage 的 auto 回写成 webrtc ----------
cv2 = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
c2 = open(cv2, encoding="utf-8").read()
if "storedTransport !== directTransport.value" in c2:
    print("[SKIP] ConsoleView.vue（已回写 auto）")
else:
    old2 = """const directTransport = ref<'h264' | 'webrtc' | 'host'>(
  storedTransport === 'h264' || storedTransport === 'host' ? storedTransport : 'webrtc',
)"""
    new2 = """const directTransport = ref<'h264' | 'webrtc' | 'host'>(
  storedTransport === 'h264' || storedTransport === 'host' ? storedTransport : 'webrtc',
)
try {
  if (storedTransport && storedTransport !== directTransport.value) {
    localStorage.setItem('videoTransport', directTransport.value)
  }
} catch {
  /* ignore */
}"""
    if c2.count(old2) != 1:
        sys.exit(f"[FAIL] ConsoleView auto 回写匹配 {c2.count(old2)} 次")
    open(cv2, "w", encoding="utf-8", newline="\n").write(c2.replace(old2, new2, 1))
    print("[OK] ConsoleView.vue（回写 auto -> webrtc）")

# ---------- 后端：host_only 时服务端也不收集 STUN ----------
ws = os.path.join(ROOT, "src/webrtc/webrtc_streamer.rs")
b = open(ws, encoding="utf-8").read()
if "webrtc_config.stun_servers.clear()" in b:
    print("[SKIP] webrtc_streamer.rs（已打过）")
else:
    old = """        if !use_turn {
            webrtc_config.turn_servers.clear();
        }"""
    new = """        if !use_turn {
            // host-only：服务端同样不收集 STUN/TURN 候选
            webrtc_config.turn_servers.clear();
            webrtc_config.stun_servers.clear();
        }"""
    if b.count(old) != 1:
        sys.exit(f"[FAIL] webrtc_streamer.rs 匹配 {b.count(old)} 次")
    open(ws, "w", encoding="utf-8", newline="\n").write(b.replace(old, new, 1))
    print("[OK] webrtc_streamer.rs")

print("模式语义补丁完成")
print("记得：cd web && npm run build；再打包 deb")
