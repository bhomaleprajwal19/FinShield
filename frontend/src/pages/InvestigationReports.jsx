import { useEffect, useState } from 'react'
import { api, downloadFile, riskText } from '../api'
import { useAnalyst } from '../auth'
import { Loading } from '../parts'

export default function InvestigationReports() {
  const { session } = useAnalyst()
  const [reports, setReports] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    let live = true
    api(`/banks/${session.bank.split(' ')[0].toLowerCase()}/investigation-reports`)
      .then((data) => live && setReports(data), (e) => live && setError(e))
    return () => { live = false }
  }, [session])
  if (!reports) return <Loading error={error} />
  return <>
    <h1>Investigation reports</h1>
    <p className="lead">Resolved reports for {session.bank} only.</p>
    {!reports.length ? <p className="quiet">No reports yet. A report appears here after a verified final decision.</p> : <section className="scroll">
      <table><thead><tr><th>Payment ID</th><th>Transaction ID</th><th>Risk</th><th>Outcome</th><th>Analyst</th><th>Resolved</th><th /></tr></thead>
        <tbody>{reports.map((row) => <tr key={row.id}><td>{row.payment_id}</td><td>{row.transaction_id}</td><td>{riskText(row.risk)}</td><td>{row.verdict === 'fraud' ? 'Confirmed fraud' : 'Legitimate'}</td><td>{row.analyst ?? '—'}</td><td>{row.report?.resolved_at ? new Date(row.report.resolved_at).toLocaleString() : '—'}</td><td><button onClick={() => downloadFile(`/banks/${session.bank.split(' ')[0].toLowerCase()}/investigation-reports/${row.id}`, `finshield-case-${row.payment_id}.json`).catch(setError)}>Download</button></td></tr>)}</tbody>
      </table>
    </section>}
    {error && <p className="problem" role="alert">{error.message}</p>}
  </>
}
