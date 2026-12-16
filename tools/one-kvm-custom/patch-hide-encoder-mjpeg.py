"""MJPEG 模式下隐藏编码器下拉。"""
import pathlib
import sys

p = pathlib.Path.home() / "one-kvm/web/src/components/VideoConfigPopover.vue"
t = p.read_text()

marker = "          <!-- Encoder -->\n          <div class=\"space-y-2\">"
replacement = "          <!-- Encoder (MJPEG 模式不需要) -->\n          <div v-if=\"displayMode !== 'mjpeg'\" class=\"space-y-2\">"

if replacement in t:
    print("SKIP")
elif marker in t:
    p.write_text(t.replace(marker, replacement, 1))
    print("OK hidden in mjpeg")
else:
    print("FAIL marker")
    sys.exit(1)
