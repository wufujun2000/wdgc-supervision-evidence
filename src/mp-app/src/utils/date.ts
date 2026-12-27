/**
 * 移动端原生日期与东八区时限工具（零第三方依赖，兼容微信小程序与 H5）。
 * 严禁在业务界面依赖本地时区误判后端 UTC rectify_deadline。
 */

const WEEKDAY_NAMES = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六']
const CN_OFFSET_MS = 8 * 60 * 60 * 1000
const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/

function pad2(n: number): string {
  return n < 10 ? `0${n}` : String(n)
}

/** 转为东八区 Date（用 UTC getter 读取东八区年月日时分） */
function toCnShiftedDate(input: Date | string | number): Date | null {
  const ms = input instanceof Date ? input.getTime() : (typeof input === 'number' ? input : Date.parse(input))
  if (Number.isNaN(ms))
    return null
  return new Date(ms + CN_OFFSET_MS)
}

/** 格式化为东八区 YYYY-MM-DD */
export function formatDateYmd(date: Date = new Date()): string {
  const shifted = toCnShiftedDate(date)
  if (!shifted)
    return ''
  return `${shifted.getUTCFullYear()}-${pad2(shifted.getUTCMonth() + 1)}-${pad2(shifted.getUTCDate())}`
}

/** 格式化为东八区 YYYY-MM-DD HH:mm */
export function formatDateTime(input: Date | string | number | null | undefined = new Date()): string {
  if (input === null || input === undefined || input === '')
    return ''
  const shifted = toCnShiftedDate(input)
  if (!shifted)
    return typeof input === 'string' ? input : ''
  const y = shifted.getUTCFullYear()
  const m = pad2(shifted.getUTCMonth() + 1)
  const d = pad2(shifted.getUTCDate())
  const hh = pad2(shifted.getUTCHours())
  const mm = pad2(shifted.getUTCMinutes())
  return `${y}-${m}-${d} ${hh}:${mm}`
}

/**
 * 将后端返回的 rectify_deadline（UTC ISO datetime 或纯日期字符串）
 * 统一转换为东八区 YYYY-MM-DD（保留 23:59:59+08:00 截止日语义）。
 */
export function formatBackendDeadlineToCnYmd(raw: string | null | undefined): string | null {
  if (!raw)
    return null
  const trimmed = raw.trim()
  if (!trimmed)
    return null
  if (DATE_ONLY_RE.test(trimmed))
    return trimmed
  // 后端有时返回无时区后缀但语义为 UTC 的 ISO 字符串，补 Z 后再按东八区换算
  const normalized = /(?:Z|[+-]\d{2}:\d{2})$/i.test(trimmed) ? trimmed : `${trimmed}Z`
  const shifted = toCnShiftedDate(normalized)
  if (!shifted)
    return null
  return `${shifted.getUTCFullYear()}-${pad2(shifted.getUTCMonth() + 1)}-${pad2(shifted.getUTCDate())}`
}

/** 格式化为今日中文日期（YYYY年M月D日 星期X，东八区） */
export function formatChineseToday(date: Date = new Date()): string {
  const shifted = toCnShiftedDate(date) ?? new Date(Date.now() + CN_OFFSET_MS)
  const y = shifted.getUTCFullYear()
  const m = shifted.getUTCMonth() + 1
  const d = shifted.getUTCDate()
  const w = WEEKDAY_NAMES[shifted.getUTCDay()] ?? ''
  return `${y}年${m}月${d}日 ${w}`
}

/** 以当前时间为基准偏移若干天，返回东八区 YYYY-MM-DD */
export function addDaysYmd(offsetDays: number, baseDate: Date = new Date()): string {
  return formatDateYmd(new Date(baseDate.getTime() + offsetDays * 86_400_000))
}

/**
 * 东八区整改期限超期判定：
 * 严格以整改期限当日 23:59:59+08:00 为截止点；兼容后端 UTC ISO datetime 或 YYYY-MM-DD。
 */
export function isDeadlineOverdue(
  deadlineRaw: string | null | undefined,
  nowMs: number = Date.now(),
): boolean {
  const deadlineYmd = formatBackendDeadlineToCnYmd(deadlineRaw)
  if (!deadlineYmd)
    return false
  const endMs = Date.parse(`${deadlineYmd}T23:59:59+08:00`)
  if (Number.isNaN(endMs))
    return false
  return nowMs > endMs
}

/** 生成本地带东八区偏移的 ISO 时间戳（提交 B007/client_clock） */
export function toCnIsoNow(date: Date = new Date()): string {
  const shifted = toCnShiftedDate(date) ?? new Date(Date.now() + CN_OFFSET_MS)
  const y = shifted.getUTCFullYear()
  const m = pad2(shifted.getUTCMonth() + 1)
  const d = pad2(shifted.getUTCDate())
  const hh = pad2(shifted.getUTCHours())
  const mm = pad2(shifted.getUTCMinutes())
  const ss = pad2(shifted.getUTCSeconds())
  const ms = String(shifted.getUTCMilliseconds()).padStart(3, '0')
  return `${y}-${m}-${d}T${hh}:${mm}:${ss}.${ms}+08:00`
}
