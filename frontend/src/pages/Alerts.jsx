import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, DECISION, downloadFile, riskText } from '../api'
import { FlagReasons, Links, Loading } from '../parts'

const VERDICT = { fraud: 'Confirmed fraud', normal: 'Marked legitimate' }

export default function Alerts() {
  const [list, setList] = useState(null)
  const [open, setOpen] = useState(null)
  const [error, setError] = useState(null)
  const [reason, setReason] = useState('')
  const [saving, setSaving] = useState(false)
  const [success, setSuccess] = useState('')

  const refresh = async (id = open?.id) => {
    const rows = await api('/alerts')
    setList(rows)
    if (id) setOpen(await api(`/alerts/${id}`))
  }
  const show = async (id) => {
    setError(null); setSuccess('')
    try {
      let item = await api(`/alerts/${id}`)
      if (item.investigation_status !== 'Resolved') {
        item = await api(`/alerts/${id}/investigation`, { action: 'open' })
        await refresh(id)
      } else setOpen(item)
      setReason('')
    } catch (e) { setError(e) }
  }
  useEffect(() => { api('/alerts').then((rows) => { setList(rows); if (rows.length) show(rows[0].id) }, setError) }, [])

  const act = async (action) => {
    if (!open || saving) return
    setSaving(true); setError(null); setSuccess('')
    try {
      const item = await api(`/alerts/${open.id}/investigation`, { action, reason })
      setOpen(item)
      setReason('')
      setList((rows) => rows.map((row) => row.id === item.id ? { ...row, ...item } : row))
      setSuccess(action === 'verification_complete' ? 'Verification recorded. You can now submit the final outcome.'
        : action === 'verify' ? 'Further verification requested and saved.'
          : action === 'fraud' ? 'Fraud decision saved and report generated.' : 'Legitimate decision saved and report generated.')
    } catch (e) { setError(e) } finally { setSaving(false) }
  }
  const clear = () => {
    const confirmed = window.confirm(`Remove all ${list.length} active cases for this bank from Alerts? Investigation history, reports, and verified training feedback will be kept.`)
    if (!confirmed) return
    api('/alerts', { confirmation: 'CLEAR ACTIVE QUEUE' }, 'DELETE')
      .then(() => { setList([]); setOpen(null); setError(null); setSuccess('Active queue cleared. Investigation history, reports, and verified training feedback were kept.') }, setError)
  }
  const report = async () => {
    try { await downloadFile(`/banks/${open.bank.split(' ')[0].toLowerCase()}/investigation-reports/${open.id}`, `finshield-case-${open.payment_id}.json`) }
    catch (e) { setError(e) }
  }
  if (!list) return <Loading error={error} />
  return <>
    <div className="row"><h1>Fraud investigations</h1>{list.length > 0 && <button onClick={clear}>Clear cases</button>}</div>
    {error && <p className="problem" role="alert">{error.message}</p>}
    {success && <p className="success" role="status">{success}</p>}
    {!list.length ? <p className="lead">No cases need review. Flagged payments appear here from <Link to="/payments">All Payments</Link>.</p> : <>
      <div className="case-counts">
        <div><span>Pending review</span><b>{list.filter((x) => x.investigation_status === 'Pending Review').length}</b></div>
        <div><span>Confirmed fraud</span><b>{list.filter((x) => x.verdict === 'fraud').length}</b></div>
        <div><span>Legitimate</span><b>{list.filter((x) => x.verdict === 'normal').length}</b></div>
        <div><span>Unresolved</span><b>{list.filter((x) => !x.verdict).length}</b></div>
      </div>
      <div className="investigation-layout">
        <section className="case-list">
          <h2>Cases</h2>
          <table className="pick"><thead><tr><th>Payment ID</th><th>Transaction ID</th><th>Risk</th><th>Status</th></tr></thead>
            <tbody>{list.map((item) => <tr key={item.id} className={open?.id === item.id ? 'on' : ''}>
              <td><button className="link" onClick={() => show(item.id)}>{item.payment_id}</button><br /><span className="quiet">{item.bank}</span></td>
              <td>{item.transaction_id}</td>
              <td>{riskText(item.risk)}</td><td><span className="status-pill">{item.investigation_status}</span></td>
            </tr>)}</tbody>
          </table>
        </section>
        {open && <section className="investigation-case">
          <div className="row"><div><h2>Payment {open.payment_id}</h2><p className="quiet">Transaction ID: {open.transaction_id}</p></div><span className="status-pill">{open.investigation_status}</span></div>
          <div className="overview-grid">
            <div><span>Bank</span><b>{open.bank}</b></div>
            <div><span>Amount</span><b>{open.details.overview?.amount == null ? 'Unavailable' : open.details.overview.amount.toFixed(2)}</b></div>
            <div><span>Fraud risk</span><b>{riskText(open.risk)}</b></div>
            <div><span>Location</span><b>{open.details.overview?.location ?? 'Not recorded'}</b></div>
            <div><span>Payment channel</span><b>{open.details.overview?.channel ?? 'Not recorded'}</b></div>
            <div><span>Decision</span><b>{VERDICT[open.verdict] ?? DECISION[open.decision]}</b></div>
          </div>
          {open.risk < 0.01 && open.decision !== 'approve' && open.details.limits?.[open.decision] != null && <p className="quiet">This payment crossed the stage {open.step} {open.decision} threshold ({riskText(open.details.limits[open.decision])}). Reason badges show contributing signals, not separate probabilities.</p>}
          <FlagReasons items={open.details.why_flagged} />
          <h3 className="section-label">Transaction network</h3>
          <Links center={open} linked={open.details.linked ?? []} total={open.details.links_total ?? 0} />
          {(!open.verdict || (open.verdict && !open.verified_at)) && <>
            <div className="case-counts" aria-label="Decision progress">
              <div><span>1. Bank verification</span><b>{open.verified_at ? 'Complete' : 'Required'}</b></div>
              <div><span>2. Final outcome</span><b>{open.verdict ? 'Submitted' : open.verified_at ? 'Ready' : 'Waiting'}</b></div>
            </div>
            <label className="decision-reason">{open.verified_at ? 'Decision remark' : 'Verification remark'}<textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} placeholder={open.verified_at ? 'Briefly explain the final outcome' : 'Briefly record what was verified'} /></label>
            <div className="decision-actions">
              {!open.verdict && <button disabled={saving || !reason.trim()} onClick={() => act('verify')}>{saving ? 'Saving…' : 'Request Further Verification'}</button>}
              {!open.verified_at && <button className="primary" disabled={saving || !reason.trim()} onClick={() => act('verification_complete')}>{saving ? 'Saving…' : 'Complete Bank Verification'}</button>}
              {!open.verdict && <>
                <button className="primary" disabled={saving || !reason.trim() || !open.verified_at} title={!open.verified_at ? 'Complete bank verification before submitting a final outcome.' : undefined} onClick={() => act('fraud')}>{saving ? 'Saving…' : 'Confirm Fraud'}</button>
                <button disabled={saving || !reason.trim() || !open.verified_at} title={!open.verified_at ? 'Complete bank verification before submitting a final outcome.' : undefined} onClick={() => act('legitimate')}>{saving ? 'Saving…' : 'Mark as Legitimate'}</button>
              </>}
            </div>
            {!open.verified_at && <p className="quiet">First enter a verification remark and complete bank verification. Then enter a decision remark to enable the final outcome buttons.</p>}
          </>}
          {open.verified_at && <p className="quiet">Verification completed by {open.verified_by} at {new Date(open.verified_at).toLocaleString()}.</p>}
          {open.report && <p><button onClick={report}>Download bank investigation report</button></p>}
          <h3 className="section-label">Investigation history</h3>
          <ol className="timeline">{(open.history ?? []).map((event, i) => <li key={`${event.timestamp_utc}-${i}`}>
            <b>{event.event}</b><span>{event.analyst}</span><time>{new Date(event.timestamp_utc).toLocaleString()}</time>
            {event.reason && <p>{event.reason}</p>}
          </li>)}</ol>
        </section>}
      </div>
    </>}
  </>
}
