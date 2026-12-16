import pathlib

p = pathlib.Path.home() / "one-kvm/web/src/composables/useH264Direct.ts"
t = p.read_text()
t = t.replace(
    "return `avc1.${hex(data[hdr + 1])}${hex(data[hdr + 2])}${hex(data[hdr + 3])}`",
    "return `avc1.${hex(data[hdr + 1] as number)}${hex(data[hdr + 2] as number)}${hex(data[hdr + 3] as number)}`",
)
t = t.replace(
    "    if (decoder.decodeQueueSize > 6 && !key) {",
    "    const dec = decoder!\n    if (dec.decodeQueueSize > 6 && !key) {",
)
t = t.replace("      decoder.decode(", "      dec.decode(")
p.write_text(t)
print("fixed useH264Direct")

p2 = pathlib.Path.home() / "one-kvm/web/src/views/ConsoleView.vue"
t2 = p2.read_text()
t2 = t2.replace(
    "  () => [h264Direct.stats.value.width, h264Direct.stats.value.height, h264Direct.state.value],",
    "  () => [h264Direct.stats.value.width, h264Direct.stats.value.height, h264Direct.state.value] as const,",
)
p2.write_text(t2)
print("fixed ConsoleView")
