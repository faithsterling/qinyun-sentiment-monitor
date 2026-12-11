/** 统一 API 请求、会话令牌、异常提示与文件下载，避免页面重复处理鉴权。 */
const API_BASE = '/api'
const TOKEN_KEY = 'sentiment_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function saveToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem('sentiment_user')
}

function authHeaders() {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return headers
}

async function errorMessage(response: Response) {
  const text = await response.text()
  try {
    const data = JSON.parse(text)
    return typeof data?.detail === 'string' ? data.detail : `请求失败（${response.status}）`
  } catch {
    return text || `请求失败（${response.status}）`
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = authHeaders()
  new Headers(options.headers).forEach((value, key) => headers.set(key, value))
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers })
  if (response.status === 401 && path !== '/auth/login') {
    clearSession()
    window.dispatchEvent(new Event('auth-expired'))
  }
  if (!response.ok) throw new Error(await errorMessage(response))
  const text = await response.text()
  if (!text) return null as T
  try { return JSON.parse(text) as T } catch { return text as T }
}

export async function downloadFile(path: string, filename: string) {
  const response = await fetch(`${API_BASE}${path}`, { headers: authHeaders() })
  if (!response.ok) throw new Error(await errorMessage(response))
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: 'POST', body: JSON.stringify(body) })
}

export function put<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: 'PUT', body: JSON.stringify(body) })
}

export function del<T>(path: string): Promise<T> {
  return request<T>(path, { method: 'DELETE' })
}
