"""给已应用的底包信息补丁加上 device_model / 主机名 / 设备型号。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    if marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


patch(
    "src/update/mod.rs",
    [
        (
            "    model: Option<String>,\n    #[serde(default)]\n    kernel: Option<String>,",
            "    model: Option<String>,\n    #[serde(default)]\n    device_model: Option<String>,\n    #[serde(default)]\n    kernel: Option<String>,",
        ),
        (
            "pub struct BaseStatusResponse {\n    pub success: bool,\n    pub model: String,\n    pub kernel: String,",
            "pub struct BaseStatusResponse {\n    pub success: bool,\n    pub model: String,\n    pub device_model: String,\n    pub kernel: String,",
        ),
        (
            """        let built_at = local
            .as_ref()
            .and_then(|manifest| manifest.built_at.clone())
            .unwrap_or_default();
        BaseStatusResponse {
            success: true,
            model,
            kernel,
            built_at,
        }""",
            """        let built_at = local
            .as_ref()
            .and_then(|manifest| manifest.built_at.clone())
            .unwrap_or_default();
        let device_model = local
            .as_ref()
            .and_then(|manifest| manifest.device_model.clone())
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| model.clone());
        BaseStatusResponse {
            success: true,
            model,
            device_model,
            kernel,
            built_at,
        }""",
        ),
    ],
    marker="device_model: String",
)

patch(
    "web/src/api/index.ts",
    [
        (
            "export interface BaseInfo {\n  success: boolean\n  model: string\n  kernel: string",
            "export interface BaseInfo {\n  success: boolean\n  model: string\n  device_model: string\n  kernel: string",
        )
    ],
    marker="device_model: string",
)

patch(
    "web/src/components/AboutSystemCards.vue",
    [
        (
            "  [t('settingsUi.architecture'), host.value?.architecture || '—'],\n",
            """  [t('settingsUi.architecture'), host.value?.architecture || '—'],
  [
    t('settingsUi.deviceModel'),
    baseInfo.value?.device_model || baseInfo.value?.model || '—',
  ],
  [t('settingsUi.hostname'), system.deviceInfo?.hostname || '—'],
""",
        )
    ],
    marker="settingsUi.deviceModel",
)

patch(
    "web/src/i18n/settings-ui.ts",
    [
        ("  buildDate: '构建日期',", "  buildDate: '构建日期',\n  deviceModel: '设备型号',"),
        ("  buildDate: 'Build Date',", "  buildDate: 'Build Date',\n  deviceModel: 'Device Model',"),
    ],
    marker="deviceModel: '设备型号'",
)

print("设备型号 / 主机名补丁完成")
