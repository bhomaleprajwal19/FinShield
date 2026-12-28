import { useEffect, useState } from 'react'

async function answer(res) {
  if (res.ok) return res.json()
  const detail = await res.json().then((b) => b.detail, () => null)
  throw new Error(typeof detail === 'string' ? detail : `The FinShield service answered with error ${res.status}`)
}

export const api = async (path, body, method = body ? 'POST' : 'GET') => answer(await fetch('/api' + path, {
  method,
  headers: body ? { 'Content-Type': 'application/json' } : undefined,
  body: body ? JSON.stringify(body) : undefined,
}))

export const sendFile = async (path, file) => answer(await fetch('/api' + path, { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: file }))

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
export const riskText = (v) => (v < 0.01 ? 'under 1%' : v > 0.995 ? 'over 99%' : pct(v))
export const DECISION = { approve: 'Approve', check: 'Ask for an extra check', hold: 'Hold for an analyst' }
export const count = (n) => n.toLocaleString('en-US')
