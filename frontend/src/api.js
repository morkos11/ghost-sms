// Thin fetch wrapper. 401 means the session ended, so go back to the login page.
export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined
  })
  let data = null
  try { data = await res.json() } catch { /* empty body */ }
  if (!res.ok) {
    let msg = data && data.detail
    if (Array.isArray(msg)) msg = msg.map(d => d.msg).join(', ')
    if (res.status === 401 && !path.startsWith('/api/auth/')) {
      if (location.pathname !== '/login') location.assign('/login')
    }
    throw new ApiError(res.status, msg || res.statusText)
  }
  return data
}

export const money = (v, d = 4) => '$' + Number(v || 0).toFixed(d)
export const clock = iso => iso ? new Date(iso).toLocaleTimeString([], { hour12: false }) : ''
export const stamp = iso => iso ? new Date(iso).toLocaleString([], { hour12: false }) : ''
