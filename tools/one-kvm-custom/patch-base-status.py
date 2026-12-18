"""给 one-kvm 增加底包版本检测。

- Rust：读取 /usr/lib/firmware/base.json（回退 /usr/lib/one-kvm/base.json），提供 /api/update/base
- 前端：设置页显示当前底包 / 最新底包 / 状态
- 不自动刷底包，只做展示
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"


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
#[derive(Debug, Clone, Deserialize)]
pub struct BaseManifest {
    #[serde(default)]
    pub models: HashMap<String, BaseReleaseInfo>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BaseReleaseInfo {
    pub latest: String,
    #[serde(default)]
    pub min_one_kvm: Option<String>,
    #[serde(default)]
    pub url: String,
    #[serde(default)]
    pub sha256: String,
    #[serde(default)]
    pub size: u64,
    #[serde(default)]
    pub notes: Vec<String>,
    #[serde(default)]
    pub published_at: Option<String>,
}

#[derive(Debug, Clone, Deserialize, Default)]
struct LocalBaseManifest {
    #[serde(default)]
    model: Option<String>,
    #[serde(default)]
    base_version: Option<String>,
    #[serde(default)]
    build_id: Option<String>,
    #[serde(default)]
    kernel: Option<String>,
    #[serde(default)]
    one_kvm_version: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct BaseCurrentStatus {
    pub version: String,
    pub build_id: Option<String>,
    pub kernel: String,
    pub known: bool,
    pub source: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct BaseStatusResponse {
    pub success: bool,
    pub model: String,
    pub current: BaseCurrentStatus,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub latest: Option<BaseReleaseInfo>,
    pub state: String,
    pub one_kvm_version: String,
}

'''

RUST_METHODS = '''
    pub async fn base_status(&self) -> BaseStatusResponse {
        let local = read_local_base_manifest();
        let (model, version, build_id, kernel, known, source) = match &local {
            Some((manifest, source)) => (
                manifest
                    .model
                    .clone()
                    .unwrap_or_else(|| "unknown".to_string()),
                manifest
                    .base_version
                    .clone()
                    .unwrap_or_else(|| "unknown".to_string()),
                manifest.build_id.clone(),
                manifest.kernel.clone().unwrap_or_else(read_kernel_release),
                true,
                (*source).to_string(),
            ),
            None => (
                "unknown".to_string(),
                "unknown".to_string(),
                None,
                read_kernel_release(),
                false,
                "unknown".to_string(),
            ),
        };

        let current = BaseCurrentStatus {
            version: version.clone(),
            build_id,
            kernel,
            known,
            source,
        };

        let mut response = BaseStatusResponse {
            success: true,
            model: model.clone(),
            current,
            latest: None,
            state: "unknown".to_string(),
            one_kvm_version: current_version_for_update(),
        };

        if !known || model == "unknown" {
            return response;
        }

        let manifest = match self.fetch_base_manifest().await {
            Ok(manifest) => manifest,
            Err(_) => {
                response.state = "offline".to_string();
                return response;
            }
        };

        let Some(latest) = manifest.models.get(&model).cloned() else {
            return response;
        };

        response.state = match compare_versions(&latest.latest, &version) {
            Ok(std::cmp::Ordering::Greater) => "outdated".to_string(),
            Ok(_) => "ok".to_string(),
            Err(_) => "unknown".to_string(),
        };
        response.latest = Some(latest);
        response
    }

    async fn fetch_base_manifest(&self) -> Result<BaseManifest> {
        {
            let cache = self.base_cache.read().await;
            if let Some((fetched_at, manifest)) = cache.as_ref() {
                if fetched_at.elapsed() < Duration::from_secs(300) {
                    return Ok(manifest.clone());
                }
            }
        }
        let manifest: BaseManifest = self.fetch_json("/v1/base.json").await?;
        *self.base_cache.write().await = Some((Instant::now(), manifest.clone()));
        Ok(manifest)
    }

'''

RUST_HELPERS = '''
fn read_local_base_manifest() -> Option<(LocalBaseManifest, &'static str)> {
    for path in ["/usr/lib/firmware/base.json", "/usr/lib/one-kvm/base.json", "/etc/one-kvm-base.json"] {
        if let Ok(text) = std::fs::read_to_string(path) {
            if let Ok(manifest) = serde_json::from_str::<LocalBaseManifest>(&text) {
                return Some((manifest, "manifest"));
            }
        }
    }
    read_os_release_base().map(|manifest| (manifest, "os-release"))
}

fn read_os_release_base() -> Option<LocalBaseManifest> {
    let text = std::fs::read_to_string("/etc/os-release").ok()?;
    let mut base_version = None;
    let mut build_id = None;
    for line in text.lines() {
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let value = value.trim_matches('"').to_string();
        match key {
            "IMAGE_VERSION" => base_version = Some(value),
            "BUILD_ID" => build_id = Some(value),
            _ => {}
        }
    }
    let base_version = base_version?;
    Some(LocalBaseManifest {
        model: None,
        base_version: Some(base_version),
        build_id,
        kernel: None,
        one_kvm_version: None,
    })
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
            "use std::sync::Arc;",
            "use std::sync::Arc;\nuse std::time::{Duration, Instant};",
        ),
        (
            "pub struct UpdateService {",
            RUST_TYPES + "pub struct UpdateService {",
        ),
        (
            "    status: RwLock<UpdateStatusResponse>,\n    upgrade_permit: Arc<Semaphore>,\n}",
            "    status: RwLock<UpdateStatusResponse>,\n    base_cache: RwLock<Option<(Instant, BaseManifest)>>,\n    upgrade_permit: Arc<Semaphore>,\n}",
        ),
        (
            "            upgrade_permit: Arc::new(Semaphore::new(1)),\n        }",
            "            base_cache: RwLock::new(None),\n            upgrade_permit: Arc::new(Semaphore::new(1)),\n        }",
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
            """export type BaseImageState = 'ok' | 'outdated' | 'unknown' | 'offline'

export interface BaseImageStatus {
  success: boolean
  model: string
  current: {
    version: string
    build_id?: string | null
    kernel: string
    known: boolean
    source: string
  }
  latest?: {
    latest: string
    min_one_kvm?: string | null
    url: string
    sha256: string
    size: number
    notes: string[]
    published_at?: string | null
  } | null
  state: BaseImageState
  one_kvm_version: string
}

export const updateApi = {""",
        ),
        (
            "  status: () =>\n    request<UpdateStatusResponse>('/update/status'),\n}",
            "  status: () =>\n    request<UpdateStatusResponse>('/update/status'),\n\n  base: () => request<BaseImageStatus>('/update/base'),\n}",
        ),
    ],
    marker="BaseImageStatus",
)

# ---------------------------------------------------------------- SettingsView

patch(
    "web/src/views/SettingsView.vue",
    [
        (
            "  type UpdateChannel,",
            "  type UpdateChannel,\n  type BaseImageStatus,",
        ),
        (
            "const updateStatus = ref<UpdateStatusResponse | null>(null)",
            "const updateStatus = ref<UpdateStatusResponse | null>(null)\nconst baseStatus = ref<BaseImageStatus | null>(null)",
        ),
        (
            "    updateOverview.value = await updateApi.overview(updateChannel.value)",
            "    updateOverview.value = await updateApi.overview(updateChannel.value)\n    await loadBaseStatus()",
        ),
        (
            "function updateStatusBadgeText(): string {",
            """async function loadBaseStatus() {
  try {
    baseStatus.value = await updateApi.base()
  } catch {
    baseStatus.value = null
  }
}

function baseStatusText(): string {
  switch (baseStatus.value?.state) {
    case 'ok':
      return t('settings.baseUpToDate')
    case 'outdated':
      return t('settings.baseOutdated')
    case 'offline':
      return t('settings.baseOffline')
    default:
      return t('settings.baseUnknown')
  }
}

function baseStatusClass(): string {
  if (baseStatus.value?.state === 'ok') return 'text-emerald-600'
  if (baseStatus.value?.state === 'outdated') return 'text-amber-600'
  return 'text-muted-foreground'
}

function updateStatusBadgeText(): string {""",
        ),
        (
            '                <section class="update-release-notes">',
            '''                <section class="space-y-2 border-t pt-4">
                  <h3 class="text-sm font-semibold">{{ t('settings.baseImage') }}</h3>
                  <div class="space-y-1 text-sm">
                    <div class="flex items-center justify-between gap-4">
                      <span class="text-muted-foreground">{{ t('settings.baseCurrent') }}</span>
                      <span>{{
                        baseStatus?.current.known
                          ? baseStatus.current.version
                          : t('common.unknown')
                      }}</span>
                    </div>
                    <div class="flex items-center justify-between gap-4">
                      <span class="text-muted-foreground">{{ t('settings.baseKernel') }}</span>
                      <span>{{ baseStatus?.current.kernel || t('common.unknown') }}</span>
                    </div>
                    <div class="flex items-center justify-between gap-4">
                      <span class="text-muted-foreground">{{ t('settings.baseLatest') }}</span>
                      <span>{{ baseStatus?.latest?.latest || t('common.unknown') }}</span>
                    </div>
                    <div class="flex items-center justify-between gap-4">
                      <span class="text-muted-foreground">{{ t('settings.baseStatus') }}</span>
                      <span :class="baseStatusClass()">{{ baseStatusText() }}</span>
                    </div>
                  </div>
                  <p
                    v-if="baseStatus?.state === 'outdated'"
                    class="text-sm text-muted-foreground"
                  >
                    {{ t('settings.baseOutdatedHint') }}
                  </p>
                  <ul
                    v-if="baseStatus?.latest?.notes?.length"
                    class="list-disc space-y-1 pl-5 text-sm text-muted-foreground"
                  >
                    <li v-for="note in baseStatus?.latest?.notes || []" :key="note">
                      {{ note }}
                    </li>
                  </ul>
                </section>
                <section class="update-release-notes">''',
        ),
    ],
    marker="baseStatus",
)

# ---------------------------------------------------------------- i18n

ZH_KEYS = """    baseImage: '底包',
    baseCurrent: '当前底包',
    baseKernel: '内核',
    baseLatest: '最新底包',
    baseStatus: '底包状态',
    baseUpToDate: '已是最新',
    baseOutdated: '有新底包，请手动刷写',
    baseUnknown: '无法识别当前底包',
    baseOffline: '暂时无法检查',
    baseOutdatedHint: '底包需要手动刷写，应用层升级不会更新内核和 DTB。',
"""

EN_KEYS = """    baseImage: 'Base Image',
    baseCurrent: 'Current Base',
    baseKernel: 'Kernel',
    baseLatest: 'Latest Base',
    baseStatus: 'Base Status',
    baseUpToDate: 'Up to date',
    baseOutdated: 'New base available, flash manually',
    baseUnknown: 'Current base unknown',
    baseOffline: 'Unable to check',
    baseOutdatedHint: 'Base images must be flashed manually; app upgrades do not update the kernel or DTB.',
"""

patch(
    "web/src/i18n/zh-CN.ts",
    [(("    releaseNotes: '更新说明',\n"), "    releaseNotes: '更新说明',\n" + ZH_KEYS)],
    marker="baseImage: '底包'",
)

patch(
    "web/src/i18n/en-US.ts",
    [(("    releaseNotes: 'Release Notes',\n"), "    releaseNotes: 'Release Notes',\n" + EN_KEYS)],
    marker="baseImage: 'Base Image'",
)

print("底包状态补丁完成")
