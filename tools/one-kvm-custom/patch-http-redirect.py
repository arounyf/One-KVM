#!/usr/bin/env python3
"""HTTP→HTTPS 跳转（端口可配置）

问题：one-kvm 0.2.9 开了 HTTPS 就只绑 https_port，http_port 完全不监听，
客户输 http://IP 直接打不开。

本补丁加一个开关 `web.http_redirect`（默认 true）：
  https_enabled=true 且 http_redirect=true 且两个端口不同时，
  在 http_port 上再起一个只返回 301/308 的小服务器，跳到 https_port。
两个端口都保持可配置（http_port / https_port）。

界面：设置 → 网络 → 端口配置里，HTTPS 开关下面多一个「启用 HTTP→HTTPS 跳转」。

幂等：检测到 http_redirect 就 SKIP（逐条判断）。

用法（任意源码根目录）：
    python3 tools/one-kvm-custom/patch-http-redirect.py [仓库根目录]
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


# ---------- 1) 存储模型：config/schema/web.rs ----------
edit(
    'src/config/schema/web.rs',
    '    pub https_enabled: bool,\n    pub ssl_cert_path: Option<String>,',
    '    pub https_enabled: bool,\n'
    '    /// 开启 HTTPS 时，是否在 http_port 上返回跳转到 https_port\n'
    '    pub http_redirect: bool,\n'
    '    pub ssl_cert_path: Option<String>,',
    'pub http_redirect: bool,',
    'schema/web.rs · WebConfig 字段',
)

edit(
    'src/config/schema/web.rs',
    '            https_enabled: false,\n            ssl_cert_path: None,',
    '            https_enabled: false,\n'
    '            http_redirect: true,\n'
    '            ssl_cert_path: None,',
    'http_redirect: true,',
    'schema/web.rs · 默认值',
)

# ---------- 2) API 类型：web/handlers/config/types.rs ----------
edit(
    'src/web/handlers/config/types.rs',
    '    pub https_enabled: bool,\n'
    '    /// Whether a custom TLS certificate is active',
    '    pub https_enabled: bool,\n'
    '    pub http_redirect: bool,\n'
    '    /// Whether a custom TLS certificate is active',
    'pub http_redirect: bool,',
    'types.rs · WebConfigResponse 字段',
)

edit(
    'src/web/handlers/config/types.rs',
    '            https_enabled: web.https_enabled,\n            has_custom_cert,',
    '            https_enabled: web.https_enabled,\n'
    '            http_redirect: web.http_redirect,\n'
    '            has_custom_cert,',
    'http_redirect: web.http_redirect,',
    'types.rs · from_stored',
)

edit(
    'src/web/handlers/config/types.rs',
    '    pub https_enabled: Option<bool>,\n    /// PEM-encoded certificate content',
    '    pub https_enabled: Option<bool>,\n'
    '    /// 开启 HTTPS 时，HTTP 端口是否跳转到 HTTPS\n'
    '    pub http_redirect: Option<bool>,\n'
    '    /// PEM-encoded certificate content',
    'pub http_redirect: Option<bool>,',
    'types.rs · WebConfigUpdate 字段',
)

edit(
    'src/web/handlers/config/types.rs',
    '        if let Some(enabled) = self.https_enabled {\n'
    '            config.https_enabled = enabled;\n'
    '        }',
    '        if let Some(enabled) = self.https_enabled {\n'
    '            config.https_enabled = enabled;\n'
    '        }\n'
    '        if let Some(redirect) = self.http_redirect {\n'
    '            config.http_redirect = redirect;\n'
    '        }',
    'config.http_redirect = redirect;',
    'types.rs · apply',
)

# ---------- 3) 主程序：起跳转监听 ----------
edit(
    'src/main.rs',
    '    let listeners = bind_tcp_listeners(&bind_ips, bind_port)?;\n',
    '    let listeners = bind_tcp_listeners(&bind_ips, bind_port)?;\n'
    '\n'
    '    // 可选：在 http_port 上起一个只做跳转的小服务（改端口后需重启生效）\n'
    '    if config.web.https_enabled\n'
    '        && config.web.http_redirect\n'
    '        && config.web.http_port != config.web.https_port\n'
    '    {\n'
    '        spawn_http_redirect(&bind_ips, config.web.http_port, config.web.https_port);\n'
    '    }\n',
    'spawn_http_redirect(',
    'main.rs · 调用跳转监听',
)

REDIRECT_FN = '''/// HTTP → HTTPS 跳转服务器。
///
/// 只服务一个端口、只回跳转，不挂任何业务路由；绑定失败只记日志，
/// 不影响主服务启动（主服务的端口已经绑好了）。
fn spawn_http_redirect(bind_ips: &[IpAddr], http_port: u16, https_port: u16) {
    for ip in bind_ips {
        let addr = SocketAddr::new(*ip, http_port);
        let listener = match bind_tcp_listener(addr) {
            Ok(listener) => listener,
            Err(err) => {
                tracing::warn!("Failed to bind HTTP redirect listener {}: {}", addr, err);
                continue;
            }
        };
        tracing::info!("Starting HTTP->HTTPS redirect server on {}", addr);
        tokio::spawn(async move {
            let listener = match tokio::net::TcpListener::from_std(listener) {
                Ok(listener) => listener,
                Err(err) => {
                    tracing::warn!("HTTP redirect listener setup failed: {}", err);
                    return;
                }
            };
            let app = axum::Router::new().fallback(move |req: axum::extract::Request| async move {
                let host = req
                    .headers()
                    .get(axum::http::header::HOST)
                    .and_then(|value| value.to_str().ok())
                    .unwrap_or("localhost");
                let host = host.split(':').next().unwrap_or("localhost").to_string();
                let path = req
                    .uri()
                    .path_and_query()
                    .map(|value| value.as_str())
                    .unwrap_or("/")
                    .to_string();
                let location = if https_port == 443 {
                    format!("https://{host}{path}")
                } else {
                    format!("https://{host}:{https_port}{path}")
                };
                axum::response::Redirect::permanent(&location)
            });
            if let Err(err) = axum::serve(listener, app).await {
                tracing::warn!("HTTP redirect server exited: {}", err);
            }
        });
    }
}

'''

path = f'{ROOT}/src/main.rs'
s = open(path, encoding='utf-8').read()
if 'fn spawn_http_redirect(' not in s:
    anchor = 'fn generate_self_signed_cert()'
    if s.count(anchor) != 1:
        sys.exit('[FAIL] main.rs: 找不到 generate_self_signed_cert 锚点')
    s = s.replace(anchor, REDIRECT_FN + anchor, 1)
    open(path, 'w', encoding='utf-8', newline='\n').write(s)
    changed.append('main.rs · spawn_http_redirect 实现')
else:
    print('[SKIP] main.rs · spawn_http_redirect 实现')

# ---------- 4) 前端 ----------
edit(
    'web/src/views/SettingsView.vue',
    '  https_enabled: false,\n  has_custom_cert: false,',
    '  https_enabled: false,\n  http_redirect: true,\n  has_custom_cert: false,',
    'http_redirect: true,',
    'SettingsView.vue · 默认值',
)

edit(
    'web/src/views/SettingsView.vue',
    '            https_enabled: webServerConfig.value.https_enabled,\n          }',
    '            https_enabled: webServerConfig.value.https_enabled,\n'
    '            http_redirect: webServerConfig.value.http_redirect,\n          }',
    'http_redirect: webServerConfig.value.http_redirect,',
    'SettingsView.vue · 保存载荷',
)

edit(
    'web/src/views/SettingsView.vue',
    '      webServerConfig.value.https_enabled = updated.https_enabled\n',
    '      webServerConfig.value.https_enabled = updated.https_enabled\n'
    '      webServerConfig.value.http_redirect = updated.http_redirect\n',
    'webServerConfig.value.http_redirect = updated.http_redirect',
    'SettingsView.vue · 回填',
)

edit(
    'web/src/views/SettingsView.vue',
    """                <!-- HTTPS toggle -->
                <div class="settings-toggle flex items-start justify-between gap-4">
                  <Label>{{ t('settings.httpsEnabled') }}</Label>
                  <Switch v-model="webServerConfig.https_enabled" />
                </div>

                <Separator />
""",
    """                <!-- HTTPS toggle -->
                <div class="settings-toggle flex items-start justify-between gap-4">
                  <Label>{{ t('settings.httpsEnabled') }}</Label>
                  <Switch v-model="webServerConfig.https_enabled" />
                </div>

                <Separator />

                <!-- HTTP -> HTTPS redirect -->
                <div class="settings-toggle flex items-start justify-between gap-4">
                  <Label>{{ t('settings.httpRedirect') }}</Label>
                  <Switch
                    v-model="webServerConfig.http_redirect"
                    :disabled="!webServerConfig.https_enabled"
                  />
                </div>

                <Separator />
""",
    "t('settings.httpRedirect')",
    'SettingsView.vue · 跳转开关',
)

edit(
    'web/src/i18n/zh-CN.ts',
    "    httpsEnabled: '启用 HTTPS',",
    "    httpsEnabled: '启用 HTTPS',\n    httpRedirect: '启用 HTTP→HTTPS 跳转',",
    'httpRedirect:',
    'i18n zh-CN',
)

edit(
    'web/src/i18n/en-US.ts',
    "    httpsEnabled: 'Enable HTTPS',",
    "    httpsEnabled: 'Enable HTTPS',\n    httpRedirect: 'Redirect HTTP to HTTPS',",
    'httpRedirect:',
    'i18n en-US',
)

# generated.ts：WebConfig / WebConfigResponse / WebConfigUpdate 三处
edit(
    'web/src/types/generated.ts',
    '\thttps_enabled: boolean;\n\tssl_cert_path?: string;',
    '\thttps_enabled: boolean;\n\thttp_redirect: boolean;\n\tssl_cert_path?: string;',
    '\thttp_redirect: boolean;\n\tssl_cert_path',
    'generated.ts · WebConfig',
)

edit(
    'web/src/types/generated.ts',
    '\thttps_enabled: boolean;\n\t/** Whether a custom TLS certificate is active',
    '\thttps_enabled: boolean;\n\thttp_redirect: boolean;\n\t/** Whether a custom TLS certificate is active',
    '\thttp_redirect: boolean;\n\t/** Whether a custom TLS',
    'generated.ts · WebConfigResponse',
)

edit(
    'web/src/types/generated.ts',
    '\thttps_enabled?: boolean;\n\t/** PEM-encoded certificate content',
    '\thttps_enabled?: boolean;\n\thttp_redirect?: boolean;\n\t/** PEM-encoded certificate content',
    '\thttp_redirect?: boolean;',
    'generated.ts · WebConfigUpdate',
)

if changed:
    print('[OK] 已修改:', ' / '.join(changed))
    print('     前端要 cd web && npm run build；后端要重编（build-manual.sh）')
else:
    print('[SKIP] 已经打过补丁')
