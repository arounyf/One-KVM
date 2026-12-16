"""去掉设置页里的 TURN 服务器/账号/密码输入框(定制版不再使用 TURN)。"""
import pathlib
import sys

p = pathlib.Path.home() / "one-kvm/web/src/views/SettingsView.vue"
t = p.read_text()

TURN_TEMPLATE = """                <Separator />
                <div class="settings-field space-y-2">
                  <Label for="turn-server">{{ t('settings.turnServer') }}</Label>
                  <Input
                    id="turn-server"
                    v-model="config.turn_server"
                    :placeholder="t('settings.turnServerPlaceholder')"
                  />
                </div>
                <div class="settings-field-list grid gap-4 sm:grid-cols-2">
                  <div class="settings-field space-y-2">
                    <Label for="turn-username">{{ t('settings.turnUsername') }}</Label>
                    <Input
                      id="turn-username"
                      v-model="config.turn_username"
                      :disabled="!config.stun_server && !config.turn_server"
                    />
                  </div>
                  <div class="settings-field space-y-2">
                    <Label for="turn-password">{{ t('settings.turnPassword') }}</Label>
                    <div class="relative">
                      <Input
                        id="turn-password"
                        v-model="config.turn_password"
                        :type="showPasswords ? 'text' : 'password'"
                        autocomplete="off"
                        :disabled="!config.stun_server && !config.turn_server"
                      />
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        class="absolute right-1 top-1/2 -translate-y-1/2 text-muted-foreground"
                        :aria-label="
                          showPasswords
                            ? t('extensions.rustdesk.hidePassword')
                            : t('extensions.rustdesk.showPassword')
                        "
                        @click="showPasswords = !showPasswords"
                      >
                        <Eye v-if="!showPasswords" class="size-4" />
                        <EyeOff v-else class="size-4" />
                      </Button>
                    </div>
                  </div>
                </div>
"""

SAVE_OLD = """        turn_server: config.value.turn_server.trim(),
        turn_username: config.value.turn_username.trim(),
        turn_password: config.value.turn_password.trim(),"""

SAVE_NEW = """        // 定制版已去掉 TURN:保存时清空,避免旧配置残留
        turn_server: '',
        turn_username: '',
        turn_password: '',"""

changed = False
if TURN_TEMPLATE in t:
    t = t.replace(TURN_TEMPLATE, "", 1)
    changed = True
    print("OK   template: TURN inputs removed")
else:
    print("SKIP template (already removed)")

if SAVE_OLD in t:
    t = t.replace(SAVE_OLD, SAVE_NEW, 1)
    changed = True
    print("OK   save: TURN fields cleared")
elif SAVE_NEW in t:
    print("SKIP save (already patched)")
else:
    print("FAIL save pattern not found")
    sys.exit(1)

if changed:
    p.write_text(t)
print("done")
