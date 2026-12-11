const DATE_TIME_FORMAT = 'YYYY-MM-DD HH:mm:ss'

/** 后端 ISO 时间按 UTC 解析并转为北京时间；来源原文中的本地时间仅规范格式。 */
export function formatDateTime(value?: string | null) {
  if (!value) return '暂无'
  const text = String(value).trim()
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(?::\d{2})?/.test(text)) return text.slice(0, 19)
  const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(text) ? `${text}Z` : text
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return text.replace('T', ' ').slice(0, 19)
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).formatToParts(date)
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === type)?.value || '00'
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}:${get('second')}`
}

export { DATE_TIME_FORMAT }
