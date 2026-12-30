import { Link } from 'react-router-dom'
import { BANK_COLOR, count, useApi } from '../api'
import { Loading } from '../parts'

export default function CentralDashboard() {
  const { data, error } = useApi('/admin/overview')
  if (!data) return <Loading error={error} />
  const sent = data.banks.filter((b) => b.status === 'sent').length
  const ready = data.banks.filter((b) => b.status === 'trained' || b.status === 'sent').length
  return <>
    <h1>Central Dashboard</h1>
    <p className="lead">Federation activity and model status across participating banks.</p>
    <div className="tiles">
      <div className="good"><span>Banks online</span><strong>{data.online} of {data.banks.length}</strong></div>
      <div><span>Teachers ready</span><strong>{ready} of {data.banks.length}</strong></div>
      <div><span>Teacher contributions received</span><strong>{sent} of {data.online}</strong></div>
      <div><span>Shared student</span><strong>{data.server.status === 'done' ? 'Ready' : data.server.status}</strong></div>
    </div>
    <section>
      <div className="row"><h2>Bank network</h2><Link to="/admin/network">View bank network</Link></div>
      <table><thead><tr><th>Bank</th><th>Status</th><th>Confirmed through</th><th>Teacher contribution</th></tr></thead>
        <tbody>{data.banks.map((b) => <tr key={b.name}><td><i className="dot" style={{ background: BANK_COLOR[b.name] }} />{b.name}</td><td>{b.status}</td><td>Stage {b.confirmed_to}</td><td>{b.status === 'sent' ? `${count(b.answers)} responses sent` : 'No contribution received'}</td></tr>)}</tbody>
      </table>
    </section>
    <section><h2>Federation activity</h2><p>Current simulation stage: <b>{data.step}</b>. Central trust and blending are handled in the federation workspace.</p><Link to="/admin/federation">Open Federation</Link></section>
  </>
}
