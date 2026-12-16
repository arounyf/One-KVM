import pathlib
import re

root = pathlib.Path.home() / "one-kvm/web/src"

# 1) 后端类型加 available
p = root / "api/index.ts"
t = p.read_text()
old = """export interface EncoderBackendInfo {
  id: string
  name: string
  is_hardware: boolean
  supported_formats: string[]
}"""
new = """export interface EncoderBackendInfo {
  id: string
  name: string
  is_hardware: boolean
  supported_formats: string[]
  available?: boolean
}"""
if new not in t:
    t = t.replace(old, new, 1)
    p.write_text(t)
    print("api type patched")

# 2) 删除未使用的三个声明
p = root / "components/VideoConfigPopover.vue"
t = p.read_text()

patterns = [
    r"const isCodecOptionDisabled = \([^)]*\): boolean => \{[\s\S]*?\n\}\n\n",
    r"const translateBackendName = \([^)]*\): string => \{[\s\S]*?\n\}\n\n",
    r"const selectedCodecInfo = computed\(\(\) => \{[\s\S]*?\n\}\)\n\n",
]
for pattern in patterns:
    t2 = re.sub(pattern, "", t, count=1)
    if t2 != t:
        t = t2

p.write_text(t)
print("popover cleaned")
