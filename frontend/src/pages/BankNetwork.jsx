import { BANK_COLOR, count, useApi } from '../api'
import { Loading } from '../parts'

export default function BankNetwork() {
  const { data, error } = useApi('/admin/overview')
  if (!data) return <Loading error={error} />
  return <>
    <h1>Bank Network</h1>
    <p className="lead">Connection and contribution status for participating bank programs.</p>
    <section><table><thead><tr><th>Bank</th><th>Program status</th><th>Teacher state</th><th>Shared responses</th><th>Confirmed through</th></tr></thead>
      <tbody>{data.banks.map((bank) => <tr key={bank.name}><td><i className="dot" style={{ background: BANK_COLOR[bank.name] }} />{bank.name}</td><td>{bank.status === 'offline' ? 'Offline' : 'Online'}</td><td>{bank.status === 'trained' || bank.status === 'sent' ? 'Ready' : bank.status}</td><td>{bank.status === 'sent' ? count(bank.answers) : '—'}</td><td>Stage {bank.confirmed_to}</td></tr>)}</tbody>
    </table></section>
  </>
}
