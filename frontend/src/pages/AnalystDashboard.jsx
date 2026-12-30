import { Link } from 'react-router-dom'
import { BANK_COLOR, count, riskText, useApi } from '../api'
import { useAnalyst } from '../auth'
import { Loading } from '../parts'

export default function AnalystDashboard() {
  const { session } = useAnalyst()
  const { data: payments, error: paymentError } = useApi(`/payments?bank=${session.bank_index}&step=49`)
  const { data: alerts, error: alertError } = useApi('/alerts')
  const { data: teacher, error: teacherError } = useApi(`/workflow/banks/${session.bank_index}/status`)
  if (!payments || !alerts || !teacher) return <Loading error={paymentError || alertError || teacherError} />
  const pending = alerts.filter((a) => !a.verdict)
  const latest = alerts.slice(0, 5)
  const bankColor = BANK_COLOR[session.bank]
  return <>
    <h1>{session.bank} dashboard</h1>
    <p className="lead">Your bank’s payment activity and investigation queue.</p>
    <div className="tiles">
      <div><span>Payments in stage {payments.step}</span><strong>{count(payments.payments.length)}</strong></div>
      <div className="bad"><span>Open investigations · all stages</span><strong>{count(pending.length)}</strong></div>
      <div className="good"><span>Confirmed fraud</span><strong>{count(alerts.filter((a) => a.verdict === 'fraud').length)}</strong></div>
      <div><span>Teacher model</span><strong>{teacher.bank.status === 'trained' || teacher.bank.status === 'sent' ? 'Ready' : teacher.bank.status}</strong></div>
    </div>
    <section>
      <div className="row"><h2>Investigation queue</h2><Link to="/alerts">Open Alerts</Link></div>
      {!latest.length ? <p className="quiet">Flagged payments will appear here automatically.</p> : <table className="pick">
        <thead><tr><th>Payment</th><th className="num">Risk</th><th>Status</th><th>Decision</th></tr></thead>
        <tbody>{latest.map((a) => <tr key={a.id}><td>{a.payment_id}</td><td className="num">{riskText(a.risk)}</td><td>{a.investigation_status}</td><td>{a.verdict ?? 'Awaiting review'}</td></tr>)}</tbody>
      </table>}
    </section>
    <section>
      <div className="row"><h2>Teacher model</h2><span><i className="dot" style={{ background: bankColor }} />{session.bank}</span></div>
      <p>Current training status: <b>{teacher.bank.status}</b>. Last reported stage: <b>{teacher.step}</b>.</p>
      <Link to="/teacher">Open your teacher model workspace</Link>
    </section>
  </>
}
