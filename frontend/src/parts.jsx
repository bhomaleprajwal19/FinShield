import { pct, riskText } from './api'

export function Loading({ error }) {
  if (!error) return <p className="loading" role="status">Loading FinShield data…</p>
  if (error.status === 401) return <p className="problem" role="alert">Your bank analyst session is no longer valid. Sign in again to continue.</p>
  if (error.status === 503) return <p className="problem" role="alert">The FinShield service is running, but this bank’s demo sign-in is not available. Check the backend configuration.</p>
  if (!error.status) return <p className="problem" role="alert">Cannot reach the FinShield API. Check that the backend is running on the same port, then reload. ({error.message})</p>
  return <p className="problem" role="alert">FinShield could not load this page (HTTP {error.status}): {error.message}</p>
}

export function Bar({ value, color = '#1b1f24', label }) {
  return (
    <span className="bar" role="img" aria-label={label ?? riskText(value)}>
      <span style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%`, background: color }} />
    </span>
  )
}

/** The main reasons behind a score: bars to the right raise the risk, bars to the left lower it. */
export function Reasons({ items }) {
  const largest = Math.max(...items.map((r) => Math.abs(r.effect)))
  return (
    <table className="reasons">
      <thead><tr><th>Reason</th><th className="num">Feature value</th><th>Lowers risk / raises risk</th></tr></thead>
      <tbody>
        {items.map((r) => {
          const w = (Math.abs(r.effect) / largest) * 50
          return (
            <tr key={r.feature}>
              <td><b>{r.name}</b><br /><span className="quiet">{r.explanation}</span></td>
              <td className="num">{signed(r.value)}</td>
              <td>
                <span className="split" role="img" aria-label={r.effect > 0 ? 'raises risk' : 'lowers risk'}>
                  <span style={r.effect > 0 ? { left: '50%', width: w + '%', background: '#c0392b' } : { right: '50%', width: w + '%', background: '#7b858f' }} />
                </span>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

export function FlagReasons({ items = [] }) {
  if (!items.length) return null
  return <section className="flag-reasons"><h3>Why Flagged?</h3><div>{items.slice(0, 3).map((reason) => <span className="flag-reason" key={reason}>{reason}</span>)}</div></section>
}

const signed = (v) => (Math.abs(v) < 0.05 ? '0.0' : (v > 0 ? '+' : '−') + Math.abs(v).toFixed(1))

/** The transaction in the middle and the ones it is linked to around it. */
export function Links({ center, linked, total, onPick }) {
  const w = 460, h = linked.length < 3 ? 110 : 250, cx = w / 2, cy = h / 2
  const color = (d) => (d === 'hold' ? '#c0392b' : d === 'check' ? '#d98a1f' : '#9aa3ab')
  return (
    <figure className={`links ${linked.length ? '' : 'links-empty'}`}>
      <div className="link-count">{linked.length ? `${total} connection${total === 1 ? '' : 's'}` : '0 connections'}</div>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={linked.length ? `Transaction with ${linked.length} linked transactions` : 'One transaction, no links'}>
        {linked.map((l, i) => {
          const a = (i / linked.length) * 2 * Math.PI, x = cx + 150 * Math.cos(a), y = cy + 88 * Math.sin(a)
          return (
            <g key={l.transaction_id} className={onPick && 'pickable'} onClick={onPick && (() => onPick(l.transaction_id))}>
              <line x1={cx} y1={cy} x2={x} y2={y} stroke="#c9ced3" strokeWidth="1.5" />
              <circle cx={x} cy={y} r="11" fill={color(l.decision)}><title>{`Payment ${l.payment_id ?? l.transaction_id}`}</title></circle>
              <text x={x} y={y + (y < cy - 5 ? -17 : 27)} textAnchor="middle">{riskText(l.risk)}</text>
            </g>
          )
        })}
        <circle cx={cx} cy={cy} r="22" fill={color(center.decision)} stroke="#1b1f24" strokeWidth="2.5"><title>{`Payment ${center.payment_id ?? center.transaction_id}`}</title></circle>
      </svg>
      <figcaption>{linked.length ? 'Connections shown are present in the transaction dataset.' : 'No linked transactions found.'}</figcaption>
    </figure>
  )
}

const HEADING = { hold: 'Why this payment is held', check: 'Why this payment needs an extra check', approve: 'Why this payment is approved' }

/** The decision in plain sentences. Every sentence comes from the service's answer; nothing is guessed. */
export function Why({ answer: a }) {
  const { limits, decision } = a
  const held = decision === 'hold', flagged = decision !== 'approve'
  const linked = a.linked ?? [], risky = linked.filter((l) => l.decision !== 'approve').length
  const pushed = a.reasons.filter((r) => (flagged ? r.effect > 0 : r.effect < 0)).slice(0, 3)
  return (
    <div className={`why ${decision}`}>
      <h3>{HEADING[decision]}</h3>
      <ul>
        <li>Its risk is <b>{riskText(a.risk)}</b>, {held ? `at or above the hold limit of ${pct(limits.hold, 1)}` : flagged ? `at or above the check limit of ${pct(limits.check, 1)}` : `below the check limit of ${pct(limits.check, 1)}`}.</li>
        {a.own_teacher !== null && <li>The shared model says {riskText(a.student)} and the bank's own model says {riskText(a.own_teacher)}.</li>}
        {a.links_total > 0 && <li>{risky
          ? `${a.links_total > linked.length ? 'At least ' : ''}${risky} of its ${a.links_total} linked payments ${risky === 1 ? 'is' : 'are'} also risky.`
          : `None of its ${a.links_total} linked payments is risky.`}</li>}
        {pushed.length > 0 && <li>The strongest signals that {flagged ? 'raised' : 'lowered'} the score: {pushed.map((r) => r.name).join(', ')}.</li>}
      </ul>
    </div>
  )
}
