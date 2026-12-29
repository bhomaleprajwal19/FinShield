import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, DECISION, riskText } from '../api'
import { Links, Loading, Reasons, Why } from '../parts'

const VERDICT = { fraud: 'Fraud', normal: 'False alarm' }

export default function Alerts() {
  const [list, setList] = useState(null)
  const [open, setOpen] = useState(null)
  const [error, setError] = useState(null)
  const show = (id) => api(`/alerts/${id}`).then(setOpen, setError)
  useEffect(() => { api('/alerts').then((l) => { setList(l); if (l.length) show(l[0].id) }, setError) }, [])
  if (!list) return <Loading error={error} />
  const decide = async (verdict) => {
    try {
      const a = await api(`/alerts/${open.id}/verdict`, { verdict })
      setOpen(a)
      setList(await api('/alerts'))
    } catch (e) { setError(e) }
  }
  const clear = () => api('/alerts', undefined, 'DELETE').then(() => { setList([]); setOpen(null) }, setError)
  return (
    <>
      <div className="row"><h1>Alerts waiting for an analyst</h1>{list.length > 0 && <button onClick={clear}>Clear the list</button>}</div>
      {error && <Loading error={error} />}
      {!list.length ? <p className="lead">No alerts yet. Payments that are held or checked on <Link to="/bank">One payment</Link> appear here, and so do payments sent from <Link to="/payments">All payments</Link>.</p> : (
        <><Scorecard list={list} />
        <div className="alerts">
          <table className="pick">
            <thead><tr><th>Transaction</th><th className="num">Risk</th><th>Verdict</th></tr></thead>
            <tbody>{list.map((a) => (
              <tr key={a.id} className={open?.id === a.id ? 'on' : ''}>
                <td><button className="link" onClick={() => show(a.id)}>{a.transaction_id}</button><br /><span className="quiet">{a.bank}</span></td>
                <td className="num">{riskText(a.risk)}</td><td>{VERDICT[a.verdict] ?? 'Open'}</td>
              </tr>))}</tbody>
          </table>
          {open && (
            <section>
              <p className="print-only"><b>FinShield case report</b>, alert {open.id}, printed {new Date().toLocaleDateString()}</p>
              <h2>Transaction {open.transaction_id}</h2>
              <p>{open.bank}, step {open.step}. Risk {riskText(open.risk)}. Decision: {DECISION[open.decision].toLowerCase()}.</p>
              <Why answer={open.details} />
              <Links center={open} linked={open.details.linked} total={open.details.links_total} />
              <Reasons items={open.details.reasons} />
              <div className="decide">
                <button className="primary" onClick={() => decide('fraud')}>This is fraud</button>
                <button onClick={() => decide('normal')}>False alarm</button>
                <button onClick={() => window.print()}>Print the case report</button>
              </div>
              <p className="print-only">Analyst's decision: {open.verdict ? VERDICT[open.verdict] : 'not decided yet'}. Signature: ______________________</p>
              {open.verdict && (
                <p aria-live="polite">Saved as <b>{VERDICT[open.verdict].toLowerCase()}</b>. {open.truth === 'unknown' ? 'The dataset has no answer for this transaction.' : <>The dataset says it was <b>{open.truth === 'fraud' ? 'fraud' : 'normal'}</b>.</>}{' '}
                  <span className="quiet">{open.details.confirm_after > 1 ? <>{open.bank} needs {open.details.confirm_after} steps to confirm a fraud. In rounds {open.step + 1} to {Math.min(49, open.step + open.details.confirm_after - 1)} of <Link to={`/train/${open.bank.split(' ')[0].toLowerCase()}`}>Train together</Link> it can already learn from this decision.</> : <>{open.bank} confirms frauds after one step, so its next training round includes this payment anyway.</>}</span></p>
              )}
            </section>
          )}
        </div></>
      )}
    </>
  )
}

function Scorecard({ list }) {
  const decided = list.filter((a) => a.verdict), known = decided.filter((a) => a.right !== null)
  return (
    <div className="verdicts scorecard">
      <div><span>Waiting</span><strong>{list.length - decided.length}</strong></div>
      <div><span>Marked as fraud</span><strong>{decided.filter((a) => a.verdict === 'fraud').length}</strong></div>
      <div><span>Marked as false alarm</span><strong>{decided.filter((a) => a.verdict === 'normal').length}</strong></div>
      <div><span>Analyst was right</span><strong>{known.length ? `${known.filter((a) => a.right).length} of ${known.length}` : '–'}</strong></div>
    </div>
  )
}
