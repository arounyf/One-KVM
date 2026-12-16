#!/usr/bin/env python3
import sys
p = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM/web/src/views/SettingsView.vue"
s = open(p, encoding="utf-8").read()
old = '''                <div class="flex items-center justify-between gap-4">
                  <div class="space-y-0.5">
                    <Label for="video-loop-out">'''
new = '''                <div
                  class="flex items-center justify-between gap-4 border-t border-border/60 pt-4"
                >
                  <div class="space-y-0.5">
                    <Label for="video-loop-out">'''
n = s.count(old)
if n != 1:
    sys.exit(f"match {n}")
open(p, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
print("ok")
