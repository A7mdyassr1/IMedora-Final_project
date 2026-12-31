import qrcode from 'qrcode-generator'

/** Light border that scanners need around the code, in modules. */
const QUIET_ZONE = 4

/** The QR code of a text as one SVG path: `size` is the side in modules, including the quiet zone. */
export function qrPath(value: string): { path: string; size: number } {
  const code = qrcode(0, 'M')
  code.addData(value, 'Byte')
  code.make()
  const count = code.getModuleCount()
  let path = ''
  for (let row = 0; row < count; row += 1) {
    for (let column = 0; column < count; column += 1) {
      if (code.isDark(row, column)) path += `M${column + QUIET_ZONE} ${row + QUIET_ZONE}h1v1h-1z`
    }
  }
  return { path, size: count + 2 * QUIET_ZONE }
}
