import pathlib

p = pathlib.Path.home() / "one-kvm/web/src/components/VideoConfigPopover.vue"
lines = p.read_text().splitlines(keepends=True)
out = []
i = 0
changed = False
while i < len(lines):
    if (
        lines[i].strip() == ':disabled="!option.available"'
        and i + 1 < len(lines)
        and "opacity-50" in lines[i + 1]
    ):
        out.append('                  class="text-xs"\n')
        i += 2
        changed = True
        continue
    out.append(lines[i])
    i += 1
p.write_text("".join(out))
print("patched" if changed else "no change")
