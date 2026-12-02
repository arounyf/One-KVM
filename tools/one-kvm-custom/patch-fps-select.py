"""修「视频配置里帧率下拉框经常是空的（显示“选择帧率...”）」。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-fps-select.py [仓库根目录]

原因（两处叠加）：
1. 面板打开时先 loadDevices()/refreshVideo()，设备列表是异步的。
   `initializeFromCurrent()` 一设置分辨率，就会触发
   `watch(resolution, chooseFps)`；此时 availableFps 还是空数组，
   chooseFps 于是把 fps 设成 `null`（`availableFps[0] ?? null`）。
   等设备列表真正加载完，没有任何逻辑再把 fps 补回来 —— 于是下拉框一直空着，
   直到用户再切一次分辨率。
2. 即使 fps 有值，只要它不在设备上报的 fps 列表里，Select 也显示占位符。

修法：
- chooseFps / chooseResolution 在列表为空时直接返回，不要把当前值清掉
- 监听 availableResolutions / availableFps，列表加载完成后重新校验一次
- 下拉框把「当前帧率」也放进选项（设备没上报也能显示真实值）
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REVERT = "--revert" in sys.argv
ROOT = ARGS[0] if ARGS else "/root/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if REVERT:
        for old, new in pairs:
            n = s.count(new)
            if n != 1:
                sys.exit(f"[FAIL-REVERT] {rel}: 匹配 {n} 次 -> {new[:70]!r}")
            s = s.replace(new, old, 1)
        open(path, "w", encoding="utf-8", newline="\n").write(s)
        print(f"[REVERT] {rel}")
        return
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/composables/useVideoDeviceConfiguration.ts", [
    (
        """  function chooseResolution() {
    if (isSourceFollowing.value) return
    const current = options.selection.resolution.value""",
        """  function chooseResolution() {
    if (isSourceFollowing.value) return
    // 设备列表还没加载出来时不要清空当前选择（否则下拉框显示空）
    if (!availableResolutions.value.length) return
    const current = options.selection.resolution.value""",
    ),
    (
        """  function chooseFps() {
    if (isSourceFollowing.value) return
    const current = options.selection.fps.value""",
        """  function chooseFps() {
    if (isSourceFollowing.value) return
    // 同上：能力列表为空时保持原值，别把 fps 清成 null
    if (!availableFps.value.length) return
    const current = options.selection.fps.value""",
    ),
    (
        """  watch(() => options.selection.format.value, chooseResolution)
  watch(() => options.selection.resolution.value, chooseFps)""",
        """  watch(() => options.selection.format.value, chooseResolution)
  watch(() => options.selection.resolution.value, chooseFps)
  // 设备/能力列表是异步加载的：加载完成后重新校验一次，避免下拉框停在空状态
  watch([availableResolutions, availableFps], () => {
    chooseResolution()
    chooseFps()
  })""",
    ),
], marker="加载完成后重新校验一次")

patch("web/src/components/VideoInputFields.vue", [
    (
        """import { useI18n } from 'vue-i18n'""",
        """import { computed } from 'vue'
import { useI18n } from 'vue-i18n'""",
    ),
    (
        """const { t } = useI18n()""",
        """const { t } = useI18n()

// 当前帧率不在设备上报的列表里时也要能显示出来（否则下拉框显示为空）
const fpsChoices = computed(() => {
  if (props.fps === null || props.fpsOptions.includes(props.fps)) return props.fpsOptions
  return [...props.fpsOptions, props.fps].sort((a, b) => b - a)
})""",
    ),
    (
        """            <SelectItem v-for="item in fpsOptions" :key="item" :value="String(item)">""",
        """            <SelectItem v-for="item in fpsChoices" :key="item" :value="String(item)">""",
    ),
], marker="fpsChoices")

print("帧率下拉框补丁完成（记得 npm run build）")
