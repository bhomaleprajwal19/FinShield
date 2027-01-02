import { useEffect, useState } from 'react'

let authExpiredHandler = null
export const registerAuthExpiredHandler = (handler) => { authExpiredHandler = handler }
const notifyAuthExpired = (message) => {
  if (authExpiredHandler) authExpiredHandler(message)
  else window.dispatchEvent(new CustomEvent('finshield-auth-expired', { detail: message }))
}

async function answer(res) {
  if (res.ok) return res.json()
  const detail = await res.json().then((b) => b.detail, () => null)
  const message = typeof detail === 'string' ? detail : Array.isArray(detail)
    ? detail.map((item) => typeof item?.msg === 'string' ? item.msg : '').filter(Boolean).join(' ') : ''
  if (res.status === 401) notifyAuthExpired(message || 'Your bank analyst session expired. Sign in again.')
  const error = new Error(message || `FinShield returned HTTP ${res.status}.`)
  error.status = res.status
  throw error
}

export const api = async (path, body, method = body ? 'POST' : 'GET') => answer(await fetch('/api' + path, {
  method,
  headers: apiHeaders(body ? { 'Content-Type': 'application/json' } : {}),
  body: body ? JSON.stringify(body) : undefined,
}))

export const apiHeaders = (headers = {}) => {
  let session = null
  try { session = JSON.parse(sessionStorage.getItem('finshield-analyst-session') || 'null') } catch { sessionStorage.removeItem('finshield-analyst-session') }
  return session?.token ? { ...headers, Authorization: `Bearer ${session.token}` } : headers
}

export const sendFile = async (path, file) => answer(await fetch('/api' + path, { method: 'POST', headers: apiHeaders({ 'Content-Type': 'text/csv' }), body: file }))

export const downloadFile = async (path, filename) => {
  const response = await fetch('/api' + path, { headers: apiHeaders() })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    if (response.status === 401) notifyAuthExpired(body.detail || 'Your bank analyst session expired. Sign in again.')
    const detail = typeof body.detail === 'string' ? body.detail : ''
    const error = new Error(detail || `Download failed (HTTP ${response.status}).`)
    error.status = response.status
    throw error
  }
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url; link.download = filename; link.click()
  URL.revokeObjectURL(url)
}

export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null })
  useEffect(() => {
    let open = true
    api(path).then((data) => open && setState({ data, error: null }), (error) => open && setState({ data: null, error }))
    return () => { open = false }
  }, [path])
  return state
}

export const BANK_COLOR = { 'Aurora Bank': '#257de0', 'Borealis Credit': '#f47230', 'Cobalt Trust': '#00b894' }
export const pct = (v, digits = 0) => (v * 100).toFixed(digits) + '%'
export const riskText = (v) => (v < 0.0001 ? 'under 0.01%' : v < 0.01 ? pct(v, 2) : v > 0.995 ? 'over 99%' : pct(v))
export const DECISION = { approve: 'Approve', check: 'Ask for an extra check', hold: 'Hold for an analyst' }
export const count = (n) => n.toLocaleString('en-US')
