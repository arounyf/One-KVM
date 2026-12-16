import pathlib

p = pathlib.Path.home() / "one-kvm/web/src/composables/useH264Direct.ts"
t = p.read_text()
t = t.replace(
    "    if (decoder.decodeQueueSize > 3 && !key) {",
    "    const dec = decoder!\n    if (dec.decodeQueueSize > 3 && !key) {",
    1,
)
t = t.replace("      decoder.decode(", "      dec.decode(", 1)
p.write_text(t)
print("patched")
