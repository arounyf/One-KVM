#!/usr/bin/env python3
"""⚠ 已弃用（2026-11-26）—— 默认不要打这个补丁，详见同目录 README。

弃用原因：
  1. 用户实际从未遇到过它要修的故障（键鼠假死、必须重启服务才能恢复）；
  2. 它不解决「睡眠后拔插唤不醒」—— 那个状态下 HID 写入返回成功、不报 eshutdown，
     看门狗连触发条件都不满足。当初把它当成唤醒问题的解法是判断错误。
脚本保留备查，不进构建流程。

--- 原始说明 ---
HID ESHUTDOWN 自愈：连续写失败超过 5 秒就自动重建 OTG gadget。

问题（2026-11-25，6.70 实测两次）：
  USB 拔插 / 被控机重启 / gadget 重建之后，`/dev/hidg*` 的端点会被内核 shutdown，
  写键鼠返回 ESHUTDOWN(108)。one-kvm 原来的恢复逻辑只是「关掉句柄再 reopen
  同一个路径」（见 src/hid/otg.rs 的 handle_write_error），但问题在端点状态、
  不在文件句柄 —— reopen 拿到的还是坏状态，于是死循环：

      INFO  Reopened HID device: /dev/hidg2
      WARN  Failed to write mouse report: ... eshutdown (108)
      INFO  Reopened HID device: /dev/hidg2          ← 无限重复

  表现：键鼠假死、「有时候唤不醒」（唤醒靠按键报告直达 S1 被控机，报告发不出去
  就唤不醒）。现场只能人工 `systemctl restart one-kvm`。

本补丁：
  1. `UsbCoordinator::force_otg_rebuild()` —— 按当前配置强制重建一次 gadget
     （prepare → reconcile → reload HID），等价于重启服务在 USB 这一层做的事。
  2. `runtime/supervisor.rs` 加看门狗：每 2 秒检查一次 HID 状态，
     若 `error_code == "eshutdown"` **持续 5 秒**（MSD 插拔的瞬时 eshutdown 不会
     触发），就触发一次重建；退避 10s → 20s → … → 120s 封顶，恢复后自动归零。

幂等：检测到 `force_otg_rebuild` / `hid_recovery_watchdog` 就跳过。

用法（任意源码根目录）：
    python3 tools/one-kvm-custom/patch-hid-eshutdown-recovery.py [仓库根目录]
"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else '/root/One-KVM'
changed = []


def edit(rel, old, new, marker, what):
    path = f'{ROOT}/{rel}'
    s = open(path, encoding='utf-8').read()
    if marker in s:
        print(f'[SKIP] {what}')
        return
    n = s.count(old)
    if n != 1:
        sys.exit(f'[FAIL] {what}: 锚点匹配 {n} 次（需要 1 次）')
    open(path, 'w', encoding='utf-8', newline='\n').write(s.replace(old, new, 1))
    changed.append(what)


# ---------- 0) OtgService::force_reconcile ----------
# reconcile_gadget() 有个短路判断：内部 state 和期望状态一致就直接返回 Ok。
# 端点被 shutdown / 节点消失时内部 state 仍然认为"gadget 正常"，所以
# apply_config() 什么都不做。这里先标脏 gadget_active 再重建。
edit(
    'src/otg/service.rs',
    '    async fn reconcile_gadget(&self) -> Result<()> {',
    '''    /// 强制重建 gadget（HID 恢复看门狗用）。
    ///
    /// `apply_config()` 在配置没变时会走到 `reconcile_gadget()` 的短路分支
    /// （内部 state 与期望一致 → 直接 Ok），所以在「端点被 shutdown / 节点消失」
    /// 这种**配置没变但实际已坏**的场景下什么都不会做。
    /// 这里先把 `gadget_active` 标脏，强制走完清理 + 重建流程。
    pub async fn force_reconcile(&self) -> Result<()> {
        {
            let mut state = self.state.write().await;
            state.gadget_active = false;
            state.hid_paths = None;
            state.hid_functions = None;
            state.configured_udc = None;
        }
        self.reconcile_gadget().await
    }

    async fn reconcile_gadget(&self) -> Result<()> {''',
    'force_reconcile',
    'service.rs · force_reconcile',
)

# ---------- 1) UsbCoordinator::force_otg_rebuild ----------
edit(
    'src/runtime/usb.rs',
    '    async fn apply_hid(',
    '''    /// 强制重建一次 USB gadget（HID ESHUTDOWN 看门狗用）。
    ///
    /// 和 `apply_config` 的区别：不比对配置，直接让 OtgService 标脏后重建，
    /// 再做「准备 → 重建 → 重载 HID」，等价于手工 `systemctl restart one-kvm`
    /// 在 USB 这一层做的事。
    pub async fn force_otg_rebuild(&self, config: &AppConfig) -> Result<()> {
        #[cfg(unix)]
        {
            self.hid.prepare_otg_rebuild().await.ok();
            self.otg.force_reconcile().await?;
            self.hid
                .reload(hid_backend_type(&config.hid))
                .await
                .map_err(|error| {
                    AppError::Config(format!("HID reload after gadget rebuild failed: {error}"))
                })?;
            Ok(())
        }
        #[cfg(not(unix))]
        {
            let _ = config;
            Ok(())
        }
    }

    async fn apply_hid(''',
    'force_otg_rebuild',
    'usb.rs · force_otg_rebuild',
)

# ---------- 2) supervisor 启动时挂看门狗 ----------
edit(
    'src/runtime/supervisor.rs',
    '''        let mut tasks = spawn_device_info_broadcaster(state, events);
        tasks.push(spawn_extension_health_check(extensions, config));
        Self { tasks }''',
    '''        let mut tasks = spawn_device_info_broadcaster(state.clone(), events);
        tasks.push(spawn_extension_health_check(extensions, config.clone()));
        tasks.push(spawn_hid_recovery_watchdog(state, config));
        Self { tasks }''',
    'hid_recovery_watchdog',
    'supervisor.rs · 挂载看门狗',
)

# ---------- 3) 看门狗本体（追加到文件末尾） ----------
WATCHDOG = '''

/// HID ESHUTDOWN 自愈看门狗。
///
/// `/dev/hidg*` 的端点被内核 shutdown 之后，one-kvm 只会 reopen 文件句柄，
/// 端点状态没变，写还是 ESHUTDOWN —— 死循环且不会自愈（现场要人工重启服务）。
/// 这里检测到持续 ESHUTDOWN 就重建一次 gadget，把「人工重启」自动化。
fn spawn_hid_recovery_watchdog(state: Arc<AppState>, config: ConfigStore) -> JoinHandle<()> {
    use crate::hid::HidBackendType;

    // MSD 插拔时 eshutdown 会短暂出现，必须持续一段时间才认定为卡死。
    // 节点消失（enoent/enodev）阈值给大一点：用户改 HID 配置时 gadget 会重建，
    // 那期间节点本来就不存在。
    const STUCK_AFTER_ESHUTDOWN: Duration = Duration::from_secs(5);
    const STUCK_AFTER_MISSING: Duration = Duration::from_secs(15);
    const FIRST_BACKOFF: Duration = Duration::from_secs(10);
    const MAX_BACKOFF: Duration = Duration::from_secs(120);

    let task = tokio::spawn(async move {
        let mut tick = tokio::time::interval(Duration::from_secs(2));
        let mut stuck_since: Option<Instant> = None;
        let mut next_attempt = Instant::now();
        let mut backoff = FIRST_BACKOFF;

        loop {
            tick.tick().await;

            if !matches!(state.hid.backend_type().await, HidBackendType::Otg { .. }) {
                stuck_since = None;
                continue;
            }

            let snapshot = state.hid.snapshot().await;
            let error_code = snapshot.error_code.as_deref();
            let threshold = match error_code {
                // 端点被 shutdown：拔插、被控机重启、gadget 重建后最常见
                Some("eshutdown") => STUCK_AFTER_ESHUTDOWN,
                // /dev/hidg* 节点不见了
                Some("enoent") | Some("enodev") => STUCK_AFTER_MISSING,
                _ => {
                    stuck_since = None;
                    backoff = FIRST_BACKOFF;
                    continue;
                }
            };

            let since = *stuck_since.get_or_insert_with(Instant::now);
            if since.elapsed() < threshold || Instant::now() < next_attempt {
                continue;
            }

            tracing::warn!(
                "HID 卡在 {} {}s 无法自愈，自动重建 OTG gadget",
                error_code.unwrap_or("?"),
                since.elapsed().as_secs()
            );

            let cfg = config.get();
            match state.usb.force_otg_rebuild(&cfg).await {
                Ok(()) => tracing::info!("OTG gadget 已重建，HID 后端已重载"),
                Err(error) => tracing::warn!("自动重建 OTG gadget 失败: {error}"),
            }

            stuck_since = None;
            next_attempt = Instant::now() + backoff;
            backoff = std::cmp::min(backoff * 2, MAX_BACKOFF);
        }
    });
    tracing::info!("HID ESHUTDOWN recovery watchdog started");
    task
}
'''

path = f'{ROOT}/src/runtime/supervisor.rs'
s = open(path, encoding='utf-8').read()
if 'fn spawn_hid_recovery_watchdog' not in s:
    open(path, 'w', encoding='utf-8', newline='\n').write(s.rstrip('\n') + WATCHDOG)
    changed.append('supervisor.rs · 看门狗实现')

if changed:
    print('[OK] 已修改:', ' / '.join(changed))
    print('     编译后生效；没有 cargo 的话在构建机上跑 build-manual.sh')
else:
    print('[SKIP] 已经打过补丁')
