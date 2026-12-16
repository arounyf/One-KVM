"""设置页:后端下拉按架构展示,不可用的置灰。"""
import pathlib
import sys

p = pathlib.Path.home() / "one-kvm/web/src/views/SettingsView.vue"
t = p.read_text()

old = """                      <SelectItem
                        v-for="backend in availableBackends"
                        :key="backend.id"
                        :value="backend.id"
                        >{{ backend.name }}
                        {{
                          backend.is_hardware
                            ? `(${t('settings.hardware')})`
                            : `(${t('settings.software')})`
                        }}</SelectItem
                      >"""
new = """                      <SelectItem
                        v-for="backend in availableBackends"
                        :key="backend.id"
                        :value="backend.id"
                        :disabled="backend.available === false"
                        >{{ backend.name }}
                        {{
                          backend.is_hardware
                            ? `(${t('settings.hardware')})`
                            : `(${t('settings.software')})`
                        }}<span v-if="backend.available === false"
                          >({{ t('actionbar.encoderUnavailable') }})</span
                        ></SelectItem
                      >"""
if new in t:
    print("SKIP settings backend")
elif old in t:
    p.write_text(t.replace(old, new, 1))
    print("OK settings backend")
else:
    print("FAIL settings backend pattern")
    sys.exit(1)
