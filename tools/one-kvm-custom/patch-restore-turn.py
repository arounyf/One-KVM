"""恢复 TURN 配置能力（默认不预装）。

- 设置页恢复 TURN 服务器/用户名/密码输入框，保存真实值而不是清空
- `/api/webrtc/ice-servers` 按配置下发 TURN（含凭据）
- 设备侧 PeerConnection 按配置加入 TURN
- 内网/overlay 访问：前端 offer 带 `host_only=true`，服务端该会话
  **不添加 TURN 服务器**，从根上避免这两种场景走中继
- 默认配置仍为空，用户自己填

用法：
    python3 tools/one-kvm-custom/patch-restore-turn.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 客户端 ICE 列表恢复 TURN ----
patch("src/web/handlers/webrtc.rs", [
    (
        """        // 定制版:不下发 TURN。用户网络已通(能打开后台)时不需要中继,
        // 下发 TURN 只会让浏览器在直连失败时静默走中继,产生大流量。
        let _ = turn_server;""",
        """        // 恢复 TURN：只有用户显式配置时才下发，默认不预装
        if let Some(turn) = turn_server {
            let username = non_empty_config_value(&config.stream.turn_username)
                .map(str::to_string);
            let credential = non_empty_config_value(&config.stream.turn_password)
                .map(str::to_string);
            ice_servers.push(IceServerInfo {
                urls: vec![turn.to_string()],
                username,
                credential,
            });
        }""",
    ),
    (
        """        // Note: TURN servers are not provided - users must configure their own
""",
        "",
    ),
], marker="恢复 TURN")

# ---- 2) 设备侧 PeerConnection 恢复 TURN ----
patch("src/webrtc/universal_session.rs", [
    (
        """        // 定制版:设备侧不再加入 TURN 服务器,只保留 STUN(可选)。
        // 没有 relay 候选,ICE 只能走 host/srflx 直连。
        if !config.webrtc.turn_servers.is_empty() {
            info!(
                "Ignoring {} TURN server(s): relay removed in custom build",
                config.webrtc.turn_servers.len()
            );
        }""",
        """        for turn in &config.webrtc.turn_servers {
            ice_servers.push(RTCIceServer {
                urls: turn.urls.clone(),
                username: turn.username.clone(),
                credential: turn.credential.clone(),
                ..Default::default()
            });
            info!("Using TURN server: {:?}", turn.urls);
        }""",
    ),
], marker="Using TURN server")

# ---- 3) offer 增加 host_only，私有地址不生成 TURN ----
patch("src/webrtc/signaling.rs", [
    (
        """pub struct OfferRequest {
    pub sdp: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub client_id: Option<String>,
}""",
        """pub struct OfferRequest {
    pub sdp: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub client_id: Option<String>,
    /// 内网/异地组网访问：本次会话不要使用 TURN
    #[serde(default)]
    pub host_only: bool,
}""",
    ),
], marker="host_only: bool")

patch("src/webrtc/webrtc_streamer.rs", [
    (
        """    pub async fn create_session(&self) -> Result<String> {
        let session_id = uuid::Uuid::new_v4().to_string();""",
        """    pub async fn create_session(&self) -> Result<String> {
        self.create_session_with_turn(true).await
    }

    /// Create a session; `use_turn=false` for private/overlay clients.
    pub async fn create_session_with_turn(&self, use_turn: bool) -> Result<String> {
        let session_id = uuid::Uuid::new_v4().to_string();""",
    ),
    (
        """        let config = self.config.read().await;
        let session_config = UniversalSessionConfig {
            webrtc: config.webrtc.clone(),""",
        """        let config = self.config.read().await;
        let mut webrtc_config = config.webrtc.clone();
        if !use_turn {
            webrtc_config.turn_servers.clear();
        }
        let session_config = UniversalSessionConfig {
            webrtc: webrtc_config,""",
    ),
], marker="create_session_with_turn")

patch("src/web/handlers/webrtc.rs", [
    (
        """            webrtc.create_session().await?
        }
    } else {
        webrtc.create_session().await?
    };""",
        """            webrtc.create_session_with_turn(!req.host_only).await?
        }
    } else {
        webrtc.create_session_with_turn(!req.host_only).await?
    };""",
    ),
], marker="create_session_with_turn(!req.host_only)")

# ---- 4) 前端设置页恢复 TURN 输入 ----
patch("web/src/views/SettingsView.vue", [
    (
        """                <div class="settings-field space-y-2">
                  <Label for="stun-server">{{ t('settings.stunServer') }}</Label>
                  <Input
                    id="stun-server"
                    v-model="config.stun_server"
                    :placeholder="t('settings.stunServerPlaceholder')"
                  />
                </div>""",
        """                <div class="settings-field space-y-2">
                  <Label for="stun-server">{{ t('settings.stunServer') }}</Label>
                  <Input
                    id="stun-server"
                    v-model="config.stun_server"
                    :placeholder="t('settings.stunServerPlaceholder')"
                  />
                </div>
                <div class="settings-field space-y-2">
                  <Label for="turn-server">{{ t('settings.turnServer') }}</Label>
                  <Input
                    id="turn-server"
                    v-model="config.turn_server"
                    :placeholder="t('settings.turnServerPlaceholder')"
                  />
                </div>
                <div class="settings-field space-y-2">
                  <Label for="turn-username">{{ t('settings.turnUsername') }}</Label>
                  <Input id="turn-username" v-model="config.turn_username" />
                </div>
                <div class="settings-field space-y-2">
                  <Label for="turn-password">{{ t('settings.turnPassword') }}</Label>
                  <Input id="turn-password" type="password" v-model="config.turn_password" />
                </div>""",
    ),
    (
        """        stun_server: config.value.stun_server.trim(),
        // 定制版已去掉 TURN:保存时清空,避免旧配置残留
        turn_server: '',
        turn_username: '',
        turn_password: '',""",
        """        stun_server: config.value.stun_server.trim(),
        turn_server: config.value.turn_server.trim(),
        turn_username: config.value.turn_username.trim(),
        turn_password: config.value.turn_password.trim(),""",
    ),
], marker="turn_server: config.value.turn_server")

# ---- 5) offer API 带 host_only ----
patch("web/src/api/index.ts", [
    (
        """  offer: (sdp: string, signal?: AbortSignal) =>
    request<{ sdp: string; session_id: string; ice_candidates: IceCandidate[] }>('/webrtc/offer', {
      method: 'POST',
      body: JSON.stringify({ sdp }),
      signal,
    }, { toastOnError: false }),""",
        """  offer: (sdp: string, hostOnly: boolean, signal?: AbortSignal) =>
    request<{ sdp: string; session_id: string; ice_candidates: IceCandidate[] }>('/webrtc/offer', {
      method: 'POST',
      body: JSON.stringify({ sdp, host_only: hostOnly }),
      signal,
    }, { toastOnError: false }),""",
    ),
], marker="host_only: hostOnly")

patch("web/src/composables/useWebRTC.ts", [
    (
        "const response = await webrtcApi.offer(offer.sdp!, abortController.signal)",
        "const hostOnly = isPrivateOrOverlayHost()\n      const response = await webrtcApi.offer(offer.sdp!, hostOnly, abortController.signal)",
    ),
], marker="hostOnly")

print("恢复 TURN 补丁完成（默认不预装；内网/overlay 不生成 TURN）")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
