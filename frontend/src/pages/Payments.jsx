import { useEffect, useRef, useState } from 'react'
import { api, BANK_COLOR, count, DECISION, pct, riskText, sendFile, useApi } from '../api'
import { Links, Loading, Reasons, Why } from '../parts'

const SHORT = { hold: 'Hold', check: 'Check', approve: 'Approve' }
const BANKS = Object.keys(BANK_COLOR)
const PAGE = 15

export default function Payments() {
  const [bank, setBank] = useState(0)
  const [step, setStep] = useState(44)
  const { data, error } = useApi(`/payments?bank=${bank}&step=${step}`)
  return (
    <>
      <h1>All payments of a bank</h1>
      <p className="lead">The screen for a bank's fraud team. The riskiest payments come first.</p>
      <div className="controls">
        <label>Bank<select value={bank} onChange={(e) => setBank(+e.target.value)}>{BANKS.map((b, i) => <option key={b} value={i}>{b}</option>)}</select></label>
        <label>Time step<select value={step} onChange={(e) => setStep(+e.target.value)}>{Array.from({ length: 15 }, (_, i) => 35 + i).map((s) => <option key={s} value={s}>{s}{s === 43 ? ' (fraud changes)' : ''}</option>)}</select></label>
      </div>
      {data ? <><List key={`${data.bank}${data.step}`} data={data} /><Strictness data={data} /></> : <Loading error={error} />}
      <FileCheck />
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
  const rows = data.payments.filter((p) => (show === 'all' || p.decision === show) && String(p.transaction_id).includes(search.trim()))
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
          <label>Find a payment<input type="search" inputMode="numeric" placeholder="Transaction number" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0) }} /></label>
        </div>
        <table className="pick">
          <thead><tr><th>Payment</th><th className="num">Risk</th><th className="num">Links</th><th>Decision</th></tr></thead>
          <tbody>
            {rows.slice(page * PAGE, (page + 1) * PAGE).map((p) => (
              <tr key={p.transaction_id} className={payment?.transaction_id === p.transaction_id ? 'on' : ''}>
                <td><button className="link" onClick={() => setTrail([p.transaction_id])}>{p.transaction_id}</button></td>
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
  const [sent, setSent] = useState(null)
  const send = () => api('/score', { transaction_id: p.transaction_id }).then(() => setSent(p.transaction_id), (e) => setSent(e))
  const follow = (id) => setTrail([...(trail.length ? trail : [p.transaction_id]), id])
  return (
    <section>
      {trail.length > 1 && <p className="trail">Trail: {trail.map((id, i) => <span key={i}>{i > 0 && ' › '}{i < trail.length - 1 ? <button className="link" onClick={() => setTrail(trail.slice(0, i + 1))}>{id}</button> : <b>{id}</b>}</span>)}</p>}
      <h2>Payment {p.transaction_id}</h2>
      <p>Risk {riskText(p.risk)}. Decision: {DECISION[p.decision].toLowerCase()}.</p>
      {p.links_total > 0 ? <>
        <Links center={p} linked={p.linked} total={p.links_total} />
        <p className="follow">Follow the trail: {p.linked.map((l) => <button className="link" key={l.transaction_id} onClick={() => follow(l.transaction_id)}>{l.transaction_id}</button>)}</p>
      </> : <p className="quiet">This payment is not linked to any other payment of the bank.</p>}
      <Why answer={p} />
      <h3>What moved the score</h3>
      <Reasons items={p.reasons} />
      {p.decision !== 'approve' && <button onClick={send} disabled={sent === p.transaction_id}>{sent === p.transaction_id ? 'Sent to Alerts' : 'Send to an analyst'}</button>}
      {sent instanceof Error && <p className="problem">{sent.message}</p>}
    </section>
  )
}

function Strictness({ data }) {
  const [share, setShare] = useState(5)
  const now = data.levels[share - 1]
  return (
    <section>
      <h2>How strict should the bank be?</h2>
      <p>Reviewing more payments finds more fraud, but it also bothers more honest customers. Move the slider to see the trade.</p>
      <label className="strict">Analysts review the riskiest {share}% of payments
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

function FileCheck() {
  const picker = useRef(null)
  const [state, setState] = useState({})
  const check = async (file, name) => {
    setState({ busy: true })
    try { setState({ rows: await sendFile('/check-file', file), name }) } catch (error) { setState({ error }) }
  }
  const sample = async () => check(await (await fetch('/api/check-file/sample.csv')).blob(), 'the sample file')
  const { rows } = state
  const [url, setUrl] = useState(null)
  useEffect(() => {
    if (!rows) return setUrl(null)
    // a leading = + - or @ would run as a formula in Excel
    const safe = (v) => (/^[=+\-@]/.test(v) ? `'${v}` : v).replaceAll('"', '""')
    const link = URL.createObjectURL(new Blob([['transaction_id,risk,decision', ...rows.map((r) => `"${safe(r.transaction_id)}",${r.risk},${r.decision}`)].join('\n')], { type: 'text/csv' }))
    setUrl(link)
    return () => URL.revokeObjectURL(link)
  }, [rows])
  return (
    <section>
      <h2>Check a whole file</h2>
      <p>A bank can try FinShield before it connects its own system. It uploads new payments and gets a risk for each one.</p>
      <div className="actions">
        <button className="primary" disabled={state.busy} onClick={() => sample().catch((error) => setState({ error }))}>Check the sample file</button>
        <button disabled={state.busy} onClick={() => picker.current.click()}>Upload a CSV file</button>
        <input ref={picker} type="file" accept=".csv,text/csv" hidden onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; if (f) check(f, f.name) }} />
        <a href="/api/check-file/sample.csv" download>Download the sample file</a>
      </div>
      <div aria-live="polite">
        {state.error && <p className="problem">{state.error.message}</p>}
        {rows && <>
          <p>Checked {count(rows.length)} payments from {state.name}: {['hold', 'check', 'approve'].map((d) => `${rows.filter((r) => r.decision === d).length} ${SHORT[d].toLowerCase()}`).join(', ')}. <a href={url ?? undefined} download="finshield_report.csv">Download the report</a></p>
          <table className="report"><thead><tr><th>Payment</th><th className="num">Risk</th><th>Decision</th></tr></thead>
            <tbody>{rows.slice(0, 10).map((r, i) => <tr key={i}><td>{r.transaction_id}</td><td className="num">{pct(r.risk, 1)}</td><td className={r.decision}>{SHORT[r.decision]}</td></tr>)}</tbody></table>
          <p className="quiet">The {Math.min(10, rows.length)} riskiest. The sample file holds some risky payments on purpose. The file check uses the student of step 49 without a bank's own teacher.</p>
        </>}
      </div>
    </section>
  )
}
