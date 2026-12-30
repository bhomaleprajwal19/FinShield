import { useState } from 'react'
import { Link } from 'react-router-dom'
import { DECISION, pct, riskText, useApi } from '../api'
import { useAnalyst } from '../auth'
import { FlagReasons, Links, Loading } from '../parts'

const SHORT = { hold: 'Hold', check: 'Check', approve: 'Approve' }
const PAGE = 15

export default function Payments() {
  const { session } = useAnalyst()
  const [step, setStep] = useState(49)
  const { data, error } = useApi(`/payments?bank=${session.bank_index}&step=${step}`)
  return (
    <>
      <h1>All payments · {session.bank}</h1>
      <p className="lead">The screen for your bank's fraud team. The riskiest payments come first.</p>
      <div className="controls">
        <label>Time step<select value={step} onChange={(e) => setStep(+e.target.value)}>{Array.from({ length: 15 }, (_, i) => 35 + i).map((s) => <option key={s} value={s}>{s}{s === 43 ? ' (fraud changes)' : ''}</option>)}</select></label>
      </div>
      {data ? <><List key={`${data.bank}${data.step}`} data={data} /><Strictness data={data} /></> : <Loading error={error} />}
    </>
  )
}

function List({ data }) {
  const [show, setShow] = useState('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [trail, setTrail] = useState([])          // the payments followed so far
  const open = trail.at(-1)
  const { data: payment } = useApi(open ? `/transactions/${open}` : `/transactions/${data.payments[0].transaction_id}`)
  const rows = data.payments.filter((p) => (show === 'all' || p.decision === show) && `${p.payment_id ?? ''} ${p.transaction_id}`.toLowerCase().includes(search.trim().toLowerCase()))
  const pages = Math.max(1, Math.ceil(rows.length / PAGE))
  const amount = (d) => data.payments.filter((p) => p.decision === d).length
  return (
    <div className="desk">
      <section>
        <div className="filters">
          <label>Show<select value={show} onChange={(e) => { setShow(e.target.value); setPage(0) }}>
            <option value="all">All {data.payments.length}</option>
            {Object.keys(SHORT).map((d) => <option key={d} value={d}>{SHORT[d]} ({amount(d)})</option>)}
          </select></label>
          <label>Find a payment<input type="search" placeholder="Payment ID" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0) }} /></label>
        </div>
        <table className="pick">
          <thead><tr><th>Payment</th><th className="num">Risk</th><th className="num">Links</th><th>Decision</th></tr></thead>
          <tbody>
            {rows.slice(page * PAGE, (page + 1) * PAGE).map((p) => (
              <tr key={p.transaction_id} className={payment?.transaction_id === p.transaction_id ? 'on' : ''}>
                <td><button className="link" onClick={() => setTrail([p.transaction_id])}>{p.payment_id}</button></td>
                <td className="num">{riskText(p.risk)}</td><td className="num">{p.links}</td><td className={p.decision}>{SHORT[p.decision]}</td>
              </tr>))}
            {!rows.length && <tr><td colSpan="4">No payment matches.</td></tr>}
          </tbody>
        </table>
        <p className="quiet">In step {data.step} the bank holds payments from {pct(data.limits.hold, 1)} risk and checks them from {pct(data.limits.check, 1)}.{data.limits.hold < 0.5 && " These limits are low because the models are less sure in this step, so FinShield also holds the riskiest 5%."}</p>
        <div className="pager"><button disabled={!page} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page + 1} of {pages}</span><button disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
      </section>
      {payment && <Case payment={payment} trail={trail} setTrail={setTrail} />}
    </div>
  )
}

function Case({ payment: p, trail, setTrail }) {
  const follow = (id) => setTrail([...(trail.length ? trail : [p.transaction_id]), id])
  const label = (id) => id === p.transaction_id ? p.payment_id : p.linked.find((x) => x.transaction_id === id)?.payment_id ?? `PAY-${id}`
  return (
    <section>
      {trail.length > 1 && <p className="trail">Trail: {trail.map((id, i) => <span key={i}>{i > 0 && ' › '}{i < trail.length - 1 ? <button className="link" onClick={() => setTrail(trail.slice(0, i + 1))}>{label(id)}</button> : <b>{label(id)}</b>}</span>)}</p>}
      <h2>Payment {p.payment_id}</h2>
      <p>Risk {riskText(p.risk)}. Decision: {DECISION[p.decision].toLowerCase()}.</p>
      {p.links_total > 0 ? <>
        <Links center={p} linked={p.linked} total={p.links_total} />
        <p className="follow">Follow the trail: {p.linked.map((l) => <button className="link" key={l.transaction_id} onClick={() => follow(l.transaction_id)}>{l.payment_id}</button>)}</p>
      </> : <p className="quiet">This payment is not linked to any other payment of the bank.</p>}
      <FlagReasons items={p.why_flagged} />
      {p.decision !== 'approve' && <p className="quiet">This payment is automatically added to your bank’s <Link to="/alerts">Alerts queue</Link>.</p>}
    </section>
  )
}

function Strictness({ data }) {
  const [share, setShare] = useState(5)
  const now = data.levels[share - 1]
  const sensitivity = share <= 3 ? 'Low' : share <= 10 ? 'Medium' : 'High'
  return (
    <section>
      <h2>Fraud detection sensitivity</h2>
      <p>Higher sensitivity sends more payments for review.</p>
      <label className="strict">{sensitivity} sensitivity · review the riskiest {share}%
        <input type="range" min="1" max="30" value={share} onChange={(e) => setShare(+e.target.value)} /></label>
      <div className="verdicts" aria-live="polite">
        <div><span>Payments reviewed</span><strong>{now.reviewed}</strong></div>
        <div><span>Frauds found</span><strong>{now.caught} of {data.frauds}</strong></div>
        <div><span>Frauds missed</span><strong>{data.frauds - now.caught}</strong></div>
        <div><span>Honest payments stopped</span><strong>{now.false_alarms}</strong></div>
      </div>
      <p className="quiet">These counts use the true answers of the test data. A real bank would only know them later. {data.bank}, step {data.step}.</p>
    </section>
  )
}
