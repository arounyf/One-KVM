#!/usr/bin/env python3
"""默认 Web 配置：80 / 443，并默认开启 HTTPS

产品决定（2026-11-27）：客户拿到机器就应该是 https://IP，
不要出现"默认 8080 还要自己改端口开 HTTPS"这种体验。

改动：
  WebConfig::default()：http_port 8080→80，https_port 8443→443，https_enabled false→true
  前端 SettingsView.vue 的初始占位值同步改（加载完会被接口数据覆盖，但首屏不能闪 8080）

注意：
  · 只影响**新配置**（#[serde(default)]），已有设备的 DB 不会变——存量机器要手动改或刷配置。
  · 80/443 是特权端口，one-kvm 服务以 root 运行（systemd unit 未降权），可以绑。
  · 配合 patch-http-redirect.py（http_redirect 默认 true）：新装即 443 起 HTTPS、
    80 自动 308 跳转。

幂等：检测到 http_port: 80 就 SKIP。
用法：python3 tools/one-kvm-custom/patch-web-defaults.py [仓库根目录]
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


edit(
    'src/config/schema/web.rs',
    '            http_port: 8080,\n'
    '            https_port: 8443,\n'
    '            bind_addresses: Vec::new(),\n'
    '            bind_address: "0.0.0.0".to_string(),\n'
    '            https_enabled: false,',
    '            http_port: 80,\n'
    '            https_port: 443,\n'
    '            bind_addresses: Vec::new(),\n'
    '            bind_address: "0.0.0.0".to_string(),\n'
    '            https_enabled: true,',
    '            http_port: 80,\n            https_port: 443,',
    'schema/web.rs · WebConfig 默认 80/443 + HTTPS 开',
)

edit(
    'web/src/views/SettingsView.vue',
    '  http_port: 8080,\n  https_port: 8443,\n',
    '  http_port: 80,\n  https_port: 443,\n',
    '  http_port: 80,\n  https_port: 443,',
    'SettingsView.vue · 初始占位值 80/443',
)

edit(
    'web/src/views/SettingsView.vue',
    "  https_enabled: false,\n  http_redirect: true,",
    "  https_enabled: true,\n  http_redirect: true,",
    "  https_enabled: true,\n  http_redirect: true,",
    'SettingsView.vue · 初始 HTTPS 开',
)

if changed:
    print('[OK] 已修改:', ' / '.join(changed))
    print('     前端 npm run build；后端 build-manual.sh')
else:
    print('[SKIP] 已经打过补丁')
