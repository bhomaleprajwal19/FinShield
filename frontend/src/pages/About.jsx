import { Link } from 'react-router-dom'
import { useApi } from '../api'
import { Loading } from '../parts'

const TEAM = [['Prajwal Bhomale', 'BEBD23239'], ['Srushti Rananaware', 'BEBD23259'], ['Kartik Yadav', 'BEBD23230'], ['Vedant Mundada', 'BEBD23201']]

const DEMO = [
  ['1 min', '/how', 'How it works', 'Choose a transaction. Show the three answers and how the server blends them.', 'Three banks see the same payment. We trust the bank with recent experience.'],
  ['3 min', '/train/aurora', 'Train together', 'Give each bank its data, train and send. Then open the central server and press Blend.', 'Only answers and fraud counts leave a bank. No customer data.'],
  ['1 min', '/bank', 'One payment', 'Pay with one transaction and show the five reasons.', 'This is what a bank sees when a customer pays.'],
  ['1 min', '/alerts', 'Alerts', 'Decide on a held payment, then see what it really was. Print the case report.', 'A person makes the last decision.'],
  ['2 min', '/simulation', 'Simulation', 'Press Play and wait for step 43.', 'Fraud changed here. The old model fails and the trust moves.'],
  ['2 min', '/research', 'Our research', 'Move a slider for each novelty, then show what we found.', 'Trusting recent experience helps after fraud changes.'],
  ['1 min', '/audit', 'Audit', 'Let Cobalt Trust lie, run the audit, then secretly change a log entry.', 'A lying bank is caught, and nobody can change a report later.'],
]

export default function About() {
  const { data, error } = useApi('/results')
  const { data: dataset } = useApi('/dataset')
  if (!data) return <Loading error={error} />
  const s = data.scores[data.main_setup], frauds = Math.round(s.finshield.frauds_after)
  const found = [['One model, never updated', s.never_retrained], ['Each bank alone', s.alone], ['FinShield', s.finshield]].map(([n, m]) => [n, Math.round(m.caught_after)])
  return (
    <>
      <div className="opening">
        <div>
          <h1>FinShield: banks that catch fraud together</h1>
          <p className="lead">Three banks train one small fraud model without sharing customer data. When criminals change their method, FinShield listens most to the bank that has already seen the new fraud.</p>
          <p className="actions"><Link className="button primary" to="/train/aurora">Start the live demo</Link><Link to="/how">See how it works</Link></p>
        </div>
        <figure className="found">
          <figcaption><b>Frauds found after fraud changed</b><br />out of {frauds}, when analysts can check 5% of payments</figcaption>
          {found.map(([name, n]) => (
            <div key={name} className={name === 'FinShield' ? 'us' : ''}><span>{name}</span><i><i style={{ width: `${(n / frauds) * 100}%` }} /></i><b>{n}</b></div>
          ))}
          <p className="quiet">Average of {data.splits} data splits, when Aurora Bank confirms fraud first. <Link to="/results">All results</Link></p>
        </figure>
      </div>

      <section>
        <h2>The project in short</h2>
        <table className="short"><tbody>
          <tr><th>Problem</th><td>Banks may not share customer data, and fraud changes faster than some banks can confirm it.</td></tr>
          <tr><th>Idea</th><td>Share answers instead of data, and trust each bank by the frauds it confirmed recently.</td></tr>
          <tr><th>Scoring data</th><td>{dataset?.rows?.toLocaleString() ?? '…'} {dataset?.dataset ?? 'transactions'}, split into three simulated banks.</td></tr>
          <tr><th>Models</th><td>{dataset?.synthetic ? 'XGBoost bank teachers and a trust-weighted XGBoost student.' : 'XGBoost and GraphSAGE + Transformer as teachers, 150 small decision trees as the student.'}</td></tr>
          <tr><th>Elliptic finding</th><td>Trust in recent experience raises PR-AUC from {s.equal.pr_auc.toFixed(3)} to {s.temporal.pr_auc.toFixed(3)}.</td></tr>
          {dataset?.synthetic && <tr><th>Synthetic mean PR-AUC</th><td>{dataset.mean_pr_auc.toFixed(3)} across steps 35–49; synthetic-data result only.</td></tr>}
          <tr><th>Safety</th><td>An auditor opens a few reported frauds, so a bank cannot gain trust by lying. In our tests a lying bank was caught in the first round.</td></tr>
        </tbody></table>
        {dataset?.synthetic && <p className="quiet">Payment scoring uses the synthetic dataset. The saved research comparisons below still describe the separate Elliptic experiment.</p>}
      </section>

      <section>
        <h2>Show it in 11 minutes</h2>
        <div className="scroll"><table className="work">
          <thead><tr><th>Time</th><th>Page</th><th>What to do</th><th>What to say</th></tr></thead>
          <tbody>{DEMO.map(([time, path, name, act, say]) => <tr key={path}><td>{time}</td><td><Link to={path}>{name}</Link></td><td>{act}</td><td>{say}</td></tr>)}</tbody>
        </table></div>
      </section>

      <section className="team">
        <h2>Team</h2>
        <ul>{TEAM.map(([n, roll]) => <li key={roll}>{n}<br /><span className="quiet">{roll}</span></li>)}</ul>
        <p className="quiet">Department of Artificial Intelligence and Data Science, Dr. D. Y. Patil Institute of Engineering, Management & Research, Akurdi, Pune. B.E. project, 2026-27.</p>
      </section>
    </>
  )
}
