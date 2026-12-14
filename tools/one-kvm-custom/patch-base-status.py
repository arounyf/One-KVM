"""给 one-kvm 增加底包信息展示（只读本地清单）。

- Rust：读取 /usr/lib/one-kvm/base.json，提供 /api/update/base
- 只返回内核版本和构建日期；不联网比较、不显示“是否最新”
- 前端：在「关于 → 版本与系统」里显示内核版本 / 构建日期
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/one-kvm"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    text = open(path, encoding="utf-8").read()
    if marker in text:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} times -> {old[:100]!r}")
        text = text.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(text)
    print(f"[OK] {rel}")


# ---------------------------------------------------------------- Rust 类型

RUST_TYPES = '''
#[derive(Debug, Clone, Deserialize, Default)]
struct LocalBaseManifest {
    #[serde(default)]
    model: Option<String>,
    #[serde(default)]
    device_model: Option<String>,
    #[serde(default)]
    kernel: Option<String>,
    #[serde(default)]
    built_at: Option<String>,
    #[serde(default)]
    #[allow(dead_code)]
    build_id: Option<String>,
    #[serde(default)]
    #[allow(dead_code)]
    git_commit: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct BaseStatusResponse {
    pub success: bool,
    pub model: String,
    pub device_model: String,
    pub kernel: String,
    pub built_at: String,
}

'''

RUST_METHODS = '''
    pub async fn base_status(&self) -> BaseStatusResponse {
        let local = read_local_base_manifest();
        let model = local
            .as_ref()
            .and_then(|manifest| manifest.model.clone())
            .unwrap_or_else(|| "unknown".to_string());
        let kernel = local
            .as_ref()
            .and_then(|manifest| manifest.kernel.clone())
            .unwrap_or_else(read_kernel_release);
        let built_at = local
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
        }
    }

'''

RUST_HELPERS = '''
fn read_local_base_manifest() -> Option<LocalBaseManifest> {
    let text = std::fs::read_to_string("/usr/lib/one-kvm/base.json").ok()?;
    serde_json::from_str::<LocalBaseManifest>(&text).ok()
}

fn read_kernel_release() -> String {
    std::fs::read_to_string("/proc/sys/kernel/osrelease")
        .map(|value| value.trim().to_string())
        .unwrap_or_default()
}

'''

patch(
    "src/update/mod.rs",
    [
        (
            "pub struct UpdateService {",
            RUST_TYPES + "pub struct UpdateService {",
        ),
        (
            "    pub async fn status(&self) -> UpdateStatusResponse {",
            RUST_METHODS + "    pub async fn status(&self) -> UpdateStatusResponse {",
        ),
        (
            "fn parse_version(input: &str) -> Result<String> {",
            RUST_HELPERS + "fn parse_version(input: &str) -> Result<String> {",
        ),
    ],
    marker="BaseStatusResponse",
)

# ---------------------------------------------------------------- handler / route

patch(
    "src/web/handlers/update_api.rs",
    [
        (
            "pub async fn update_status(\n    State(state): State<Arc<AppState>>,\n) -> Result<Json<UpdateStatusResponse>> {\n    Ok(Json(state.update.status().await))\n}",
            "pub async fn update_status(\n    State(state): State<Arc<AppState>>,\n) -> Result<Json<UpdateStatusResponse>> {\n    Ok(Json(state.update.status().await))\n}\n\npub async fn update_base(\n    State(state): State<Arc<AppState>>,\n) -> Json<crate::update::BaseStatusResponse> {\n    Json(state.update.base_status().await)\n}",
        ),
    ],
    marker="update_base",
)

patch(
    "src/web/routes.rs",
    [
        (
            '        .route("/update/status", get(handlers::update_status))',
            '        .route("/update/status", get(handlers::update_status))\n        .route("/update/base", get(handlers::update_base))',
        ),
    ],
    marker="/update/base",
)

# ---------------------------------------------------------------- 前端 API

patch(
    "web/src/api/index.ts",
    [
        (
            "export const updateApi = {",
            """export interface BaseInfo {
  success: boolean
  model: string
  device_model: string
  kernel: string
  built_at: string
}

export const updateApi = {""",
        ),
        (
            "  status: () =>\n    request<UpdateStatusResponse>('/update/status'),",
            "  status: () =>\n    request<UpdateStatusResponse>('/update/status'),\n\n  base: () => request<BaseInfo>('/update/base'),",
        ),
    ],
    marker="BaseInfo",
)

# ---------------------------------------------------------------- AboutSystemCards

patch(
    "web/src/components/AboutSystemCards.vue",
    [
        (
            "import { useSystemStore } from '@/stores/system'",
            "import { useSystemStore } from '@/stores/system'\nimport { updateApi, type BaseInfo } from '@/api'",
        ),
        (
            "const failed = ref(false)",
            "const failed = ref(false)\nconst baseInfo = ref<BaseInfo | null>(null)",
        ),
        (
            "    await system.fetchSystemInfo()",
            """    await system.fetchSystemInfo()
    try {
      baseInfo.value = await updateApi.base()
    } catch {
      baseInfo.value = null
    }""",
        ),
        (
            "  [t('settingsUi.architecture'), host.value?.architecture || '—'],\n",
            """  [t('settingsUi.architecture'), host.value?.architecture || '—'],
  [
    t('settingsUi.deviceModel'),
    baseInfo.value?.device_model || baseInfo.value?.model || '—',
  ],
  [t('settingsUi.hostname'), system.deviceInfo?.hostname || '—'],
""",
        ),
        (
            "  [t('settingsUi.kernel'), host.value?.kernel || '—'],\n",
            """  [t('settingsUi.kernel'), baseInfo.value?.kernel || host.value?.kernel || '—'],
  [t('settingsUi.buildDate'), (baseInfo.value?.built_at || '').slice(0, 10) || '—'],
""",
        ),
    ],
    marker="baseInfo",
)

# ---------------------------------------------------------------- i18n

ZH_KEYS = """  buildDate: '构建日期',
  deviceModel: '设备型号',
"""

EN_KEYS = """  buildDate: 'Build Date',
  deviceModel: 'Device Model',
"""

patch(
    "web/src/i18n/settings-ui.ts",
    [
        ("  hostname: '主机名',", "  hostname: '主机名',\n" + ZH_KEYS),
        ("  hostname: 'Hostname',", "  hostname: 'Hostname',\n" + EN_KEYS),
    ],
    marker="buildDate: '构建日期'",
)

print("底包信息补丁完成")
