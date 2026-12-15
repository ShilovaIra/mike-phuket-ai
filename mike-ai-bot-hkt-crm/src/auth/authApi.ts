const API_BASE = import.meta.env.VITE_API_BASE_URL ?? ''

export type CrmSession = {
  email: string
  accessToken: string
}

const SESSION_KEY = 'mike-ai-crm-session'
export const SESSION_EVENT = 'mike-ai-crm-session'

export type LoginResult = { ok: true; session: CrmSession } | { ok: false; error: string }

export function getAccessToken(): string | null {
  return authApi.getSession()?.accessToken ?? null
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getAccessToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (response.status === 401 && path !== '/api/crm/login') authApi.logout()
  return response
}

export const authApi = {
  getSession(): CrmSession | null {
    const raw = localStorage.getItem(SESSION_KEY)
    if (!raw) return null
    try {
      return JSON.parse(raw) as CrmSession
    } catch {
      return null
    }
  },

  async login(email: string, password: string): Promise<LoginResult> {
    const response = await fetch(`${API_BASE}/api/crm/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!response.ok) return { ok: false, error: 'Неверный email или пароль' }
    const body = (await response.json()) as { access_token: string }
    const session: CrmSession = { email, accessToken: body.access_token }
    localStorage.setItem(SESSION_KEY, JSON.stringify(session))
    window.dispatchEvent(new Event(SESSION_EVENT))
    return { ok: true, session }
  },

  logout(): void {
    localStorage.removeItem(SESSION_KEY)
    window.dispatchEvent(new Event(SESSION_EVENT))
  },
}
