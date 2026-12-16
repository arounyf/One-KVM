#!/usr/bin/env python3
"""给 ttyd 换专业代码编辑器配色（One Dark / One Light）+ 等宽编程字体。

ttyd 只是终端，不做语法解析；这里做的是 xterm.js 的 16 色 ANSI 调色板、
字体、光标和滚动缓冲，让终端观感和 VS Code / Atom 一类编辑器一致。
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")

CONTENT = r'''export interface TerminalTheme {
  background: string
  foreground: string
  cursor: string
  cursorAccent: string
  selectionBackground: string
  black: string
  red: string
  green: string
  yellow: string
  blue: string
  magenta: string
  cyan: string
  white: string
  brightBlack: string
  brightRed: string
  brightGreen: string
  brightYellow: string
  brightBlue: string
  brightMagenta: string
  brightCyan: string
  brightWhite: string
}

/** One Light（Atom / VS Code 经典浅色主题） */
const LIGHT_THEME: TerminalTheme = {
  background: '#fafafa',
  foreground: '#383a42',
  cursor: '#526fff',
  cursorAccent: '#fafafa',
  selectionBackground: '#e5e5e6',
  black: '#383a42',
  red: '#e45649',
  green: '#50a14f',
  yellow: '#c18401',
  blue: '#4078f2',
  magenta: '#a626a4',
  cyan: '#0184bc',
  white: '#a0a1a7',
  brightBlack: '#4f525e',
  brightRed: '#e06c75',
  brightGreen: '#98c379',
  brightYellow: '#e5c07b',
  brightBlue: '#61afef',
  brightMagenta: '#c678dd',
  brightCyan: '#56b6c2',
  brightWhite: '#ffffff',
}

/** One Dark（Atom / VS Code 经典深色主题） */
const DARK_THEME: TerminalTheme = {
  background: '#282c34',
  foreground: '#abb2bf',
  cursor: '#528bff',
  cursorAccent: '#282c34',
  selectionBackground: '#3e4451',
  black: '#1e2127',
  red: '#e06c75',
  green: '#98c379',
  yellow: '#d19a66',
  blue: '#61afef',
  magenta: '#c678dd',
  cyan: '#56b6c2',
  white: '#abb2bf',
  brightBlack: '#5c6370',
  brightRed: '#e06c75',
  brightGreen: '#98c379',
  brightYellow: '#e5c07b',
  brightBlue: '#61afef',
  brightMagenta: '#c678dd',
  brightCyan: '#56b6c2',
  brightWhite: '#ffffff',
}

export function terminalTheme(dark: boolean): TerminalTheme {
  return dark ? DARK_THEME : LIGHT_THEME
}

/** 优先用本机编程字体，缺失时回落到系统等宽字体 */
const TERMINAL_FONT = [
  '"JetBrains Mono"',
  '"Cascadia Code"',
  '"Fira Code"',
  '"SFMono-Regular"',
  'Consolas',
  '"Liberation Mono"',
  'Menlo',
  'monospace',
].join(', ')

/** ttyd 支持通过 URL query 覆盖 xterm.js 的 client option。 */
export function terminalUrl(dark: boolean): string {
  const params = new URLSearchParams({
    theme: JSON.stringify(terminalTheme(dark)),
    fontFamily: TERMINAL_FONT,
    fontSize: '14',
    cursorBlink: 'true',
    cursorStyle: 'bar',
    scrollback: '5000',
  })
  return `/api/terminal/?${params.toString()}`
}
'''

p = ROOT / "web/src/lib/terminalTheme.ts"
p.write_text(CONTENT, encoding="utf-8", newline="\n")
print(f"[OK] {p.relative_to(ROOT)}")
print("终端专业配色补丁完成")
