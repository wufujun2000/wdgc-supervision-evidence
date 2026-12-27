/** 密码复杂度提示与手机号默认脱敏工具 */
export const PASSWORD_COMPLEXITY_HINT = '8~32 位，且至少包含大写字母、小写字母、数字、特殊符号中的 3 类'

export function validatePasswordComplexity(
  value: string,
  oldPassword?: string,
  mobile?: string,
): string | null {
  if (value.length < 8 || value.length > 32)
    return '密码长度须为 8~32 位'
  const categories = [
    /[A-Z]/.test(value),
    /[a-z]/.test(value),
    /\d/.test(value),
    /[^A-Z0-9]/i.test(value),
  ].filter(Boolean).length
  if (categories < 3)
    return PASSWORD_COMPLEXITY_HINT
  if (oldPassword && value === oldPassword)
    return '新密码不得与当前密码相同'
  if (mobile && value === mobile)
    return '新密码不得与登录手机号相同'
  return null
}

/** 默认脱敏手机号（138****0001）；已脱敏字符串原样返回 */
export function maskMobile(mobile: string | null | undefined, reveal = false): string {
  if (!mobile)
    return '未绑定'
  const clean = mobile.trim()
  if (!clean)
    return '未绑定'
  if (reveal)
    return clean
  if (clean.includes('*'))
    return clean
  if (/^\d{11}$/.test(clean))
    return `${clean.slice(0, 3)}****${clean.slice(7)}`
  if (clean.length >= 7)
    return `${clean.slice(0, 3)}****${clean.slice(-4)}`
  return '****'
}

/** 生成客户端唯一影像 GUID（RFC4122 v4，兼容旧微信基础库无 crypto.randomUUID） */
export function generateMediaGuid(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function')
    return globalThis.crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = Math.floor(Math.random() * 16)
    const v = c === 'x' ? r : ((r & 0x3) | 0x8)
    return v.toString(16)
  })
}
