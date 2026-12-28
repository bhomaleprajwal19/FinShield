import { riskText } from './api'

export function Loading({ error }) {
  return <p className="quiet">{error ? <>Cannot reach the FinShield service. Start it first, then reload this page. ({error.message})</> : 'Loading…'}</p>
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
      <thead><tr><th>Reason</th><th className="num">Value</th><th>Lowers risk / raises risk</th></tr></thead>
      <tbody>
        {items.map((r) => {
          const w = (Math.abs(r.effect) / largest) * 50
          return (
            <tr key={r.feature}>
              <td>{r.name}</td>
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

const signed = (v) => (Math.abs(v) < 0.05 ? '0.0' : (v > 0 ? '+' : '−') + Math.abs(v).toFixed(1))

/** The transaction in the middle and the ones it is linked to around it. */
export function Links({ center, linked, total, onPick }) {
  const w = 460, h = linked.length < 3 ? 110 : 250, cx = w / 2, cy = h / 2
  const color = (d) => (d === 'hold' ? '#c0392b' : d === 'check' ? '#d98a1f' : '#9aa3ab')
  return (
    <figure className="links">
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`Transaction with ${linked.length} linked transactions`}>
        {linked.map((l, i) => {
          const a = (i / linked.length) * 2 * Math.PI, x = cx + 150 * Math.cos(a), y = cy + 88 * Math.sin(a)
          return (
            <g key={l.transaction_id} className={onPick && 'pickable'} onClick={onPick && (() => onPick(l.transaction_id))}>
              <line x1={cx} y1={cy} x2={x} y2={y} stroke="#c9ced3" strokeWidth="1.5" />
              <circle cx={x} cy={y} r="11" fill={color(l.decision)}><title>{`Transaction ${l.transaction_id}`}</title></circle>
              <text x={x} y={y + (y < cy - 5 ? -17 : 27)} textAnchor="middle">{riskText(l.risk)}</text>
            </g>
          )
        })}
        <circle cx={cx} cy={cy} r="17" fill={color(center.decision)} stroke="#1b1f24" strokeWidth="2.5" />
      </svg>
      <figcaption>
        This transaction is in the middle. {linked.length < total ? `The ${linked.length} riskiest of its ${total} linked transactions are` : 'Its linked transactions are'} around
        it, each with its own risk. Red would be held, orange checked, grey approved.
      </figcaption>
    </figure>
  )
}
