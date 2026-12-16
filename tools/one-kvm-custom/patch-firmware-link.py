"""在「版本与系统」项目链接里加「固件下载」。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")

p = ROOT / "web/src/components/AboutSystemCards.vue"
s = p.read_text(encoding="utf-8")
old = '''        ><a href="https://docs.runyf.cn/kvm/" target="_blank" rel="noopener noreferrer"
          >{{ t('settingsUi.docs') }}<ExternalLink /></a
        ><a
          href="https://github.com/arounyf/One-KVM/issues"'''
new = '''        ><a href="https://docs.runyf.cn/kvm/" target="_blank" rel="noopener noreferrer"
          >{{ t('settingsUi.docs') }}<ExternalLink /></a
        ><a href="https://docs.runyf.cn/kvm/changelog/" target="_blank" rel="noopener noreferrer"
          >{{ t('settingsUi.firmwareDownload') }}<ExternalLink /></a
        ><a
          href="https://github.com/arounyf/One-KVM/issues"'''
if "firmwareDownload" in s:
    print("[SKIP] link already present")
else:
    if old not in s:
        sys.exit("[FAIL] AboutSystemCards anchor not found")
    s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] link inserted")

p = ROOT / "web/src/i18n/settings-ui.ts"
s = p.read_text(encoding="utf-8")
if "firmwareDownload" not in s:
    s = s.replace("  docs: '使用文档',", "  docs: '使用文档',\n  firmwareDownload: '固件下载',", 1)
    s = s.replace("  docs: 'Documentation',", "  docs: 'Documentation',\n  firmwareDownload: 'Firmware Downloads',", 1)
    p.write_text(s, encoding="utf-8")
    print("[OK] i18n inserted")
else:
    print("[SKIP] i18n already present")
