import pathlib
import re

p = pathlib.Path.home() / "one-kvm/web/src/components/VideoConfigPopover.vue"
t = p.read_text()
pattern = r"// Available codecs for selection[\s\S]*?\n\}\)\n\nconst availableFormatOptions"
replacement = "const availableFormatOptions"
t2 = re.sub(pattern, replacement, t, count=1)
if t2 == t:
    print("FAIL pattern")
else:
    p.write_text(t2)
    print("removed availableCodecs")
