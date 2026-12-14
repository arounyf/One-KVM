export interface TerminalTheme {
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

export function terminalTheme(): TerminalTheme {
  return DARK_THEME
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
export function terminalUrl(): string {
  const params = new URLSearchParams({
    theme: JSON.stringify(DARK_THEME),
    fontFamily: TERMINAL_FONT,
    fontSize: '14',
    cursorBlink: 'true',
    cursorStyle: 'bar',
    scrollback: '5000',
    disableLeaveAlert: 'true',
  })
  return `/api/terminal/?${params.toString()}`
}
