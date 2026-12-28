import { useState } from 'react'
import { useApi } from '../api'
import { Bar, Loading } from '../parts'
import { Link } from 'react-router-dom'

const ROWS = [
  ['pooled', 'One model on all banks’ raw data', 'Not allowed in real life. It shows the price of privacy.'],
  ['finshield', 'FinShield', 'Trust weighting, student and own teacher together'],
  ['alone', 'Each bank alone', 'Keeps retraining, but gets no help from others'],
  ['equal', 'Same method, equal trust', 'Every bank counts the same'],
  ['never_retrained', 'Trained once, never updated', 'How our first version worked'],
]
const PARTS = [
  ['finshield', 'Complete FinShield'],
  ['temporal_tx', 'Without fraud-aware lessons'],
  ['temporal', 'Also without per-transaction weights'],
  ['equal', 'Also without trust in recent experience'],
  ['no_practice', 'Complete, but without practice questions'],
  ['student_only', 'Complete, but the bank uses only the student'],
  ['graph', 'Complete, but with a GraphSAGE student'],
]
const f = (v) => v.toFixed(3)

export default function Results() {
  const { data, error } = useApi('/results')
  const [setup, setSetup] = useState(null)
  if (!data) return <Loading error={error} />
  const s = data.scores[setup ?? data.main_setup], main = data.scores[data.main_setup]
  return (
    <>
      <h1>How well it works</h1>
      <p className="lead">
        After fraud changed, a model that was trained once caught {Math.round(main.never_retrained.caught_after)} of {Math.round(main.finshield.frauds_after)} frauds.
        FinShield caught {Math.round(main.finshield.caught_after)}, and each bank alone caught {Math.round(main.alone.caught_after)}.
        This is when {data.setups[data.main_setup]}. When Cobalt Trust confirms first, FinShield does not help.
      </p>
      <section>
        <div className="row"><h2>Comparison</h2>
          <label>Who confirms fraud first?{' '}
            <select value={setup ?? data.main_setup} onChange={(e) => setSetup(e.target.value)}>{Object.entries(data.setups).map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>
          </label>
        </div>
        <div className="scroll"><table>
          <thead><tr><th>Method</th><th>PR-AUC, all test steps</th><th className="num">PR-AUC after the change</th><th className="num">Frauds caught after the change</th><th className="num">ROC-AUC</th></tr></thead>
          <tbody>{ROWS.map(([m, name, note]) => (
            <tr key={m} className={m === 'finshield' ? 'ours' : ''}>
              <td>{name}<br /><span className="quiet">{note}</span></td>
              <td><div className="barcell"><Bar value={s[m].pr_auc} color={m === 'finshield' ? '#1b1f24' : '#a7afb6'} label={f(s[m].pr_auc)} /><b>{f(s[m].pr_auc)}</b></div></td>
              <td className="num">{f(s[m].pr_auc_after)}</td>
              <td className="num">{Math.round(s[m].caught_after)} of {Math.round(s[m].frauds_after)}</td>
              <td className="num">{f(s[m].roc_auc)}</td>
            </tr>))}</tbody>
        </table></div>
        <p className="quiet">Averages over {data.splits} different ways of splitting the data between banks. In this setup FinShield beat equal trust in {s.finshield.wins_vs_equal} of {data.splits} splits and each bank alone in {s.finshield.wins_vs_alone} of {data.splits}. PR-AUC measures how well real frauds rise to the top of the list; 1.0 is perfect.</p>
      </section>

      <section>
        <h2>How many payments must analysts check?</h2>
        <Workload key={setup} data={data} setup={setup ?? data.main_setup} />
      </section>

      <section>
        <h2>Which bank gains from joining</h2>
        <table>
          <thead><tr><th>PR-AUC on the bank’s own payments</th><th className="num">Alone</th><th className="num">With FinShield</th><th className="num">Change</th></tr></thead>
          <tbody>{data.banks.map((b, k) => { const a = s.alone[`pr_auc_bank_${k}`], w = s.finshield[`pr_auc_bank_${k}`]; return (
            <tr key={b}><td>{b}</td><td className="num">{f(a)}</td><td className="num">{f(w)}</td><td className="num">{w >= a ? '+' : '−'}{f(Math.abs(w - a))}</td></tr>) })}</tbody>
        </table>
      </section>

      <section>
        <h2>What each part adds</h2>
        <p>We removed parts and tested again. This test uses the setup where {data.setups[data.main_setup]}.</p>
        <p><strong>Trusting recent experience does nearly all the work.</strong> The per-transaction weights, the fraud-aware lessons and the practice questions change the score by {f(0.002)} or less, which is smaller than the difference between data splits.</p>
        <table>
          <thead><tr><th>Version</th><th className="num">PR-AUC, all test steps</th><th className="num">After the change</th></tr></thead>
          <tbody>{PARTS.filter(([m]) => main[m]).map(([m, name]) => (
            <tr key={m} className={m === 'finshield' ? 'ours' : ''}><td>{name}</td><td className="num">{f(main[m].pr_auc)} <span className="quiet">± {f(main[m].pr_auc_sd)}</span></td><td className="num">{f(main[m].pr_auc_after)} <span className="quiet">± {f(main[m].pr_auc_after_sd)}</span></td></tr>))}</tbody>
        </table>
      </section>

      <section>
        <h2>What we do not claim</h2>
        <ul>
          <li>The three banks are simulated from one public Bitcoin dataset. We have not tested the system with a real bank.</li>
          <li>We cannot show that per-transaction weights or fraud-aware lessons improve the result on this dataset.</li>
          <li>Without the audit, one lying bank pushes the result below equal trust. The audit needs a neutral person who may look at a few real cases. We tested it only on simulated lies.</li>
          <li>FinShield depends on which bank is fast. With Cobalt Trust first it is level with equal trust and with each bank alone.</li>
          <li>We designed the method while looking at these test steps. On a second dataset of card payments it did not beat equal trust. <Link to="/research">See that test</Link>.</li>
          <li>Banks share predictions and fraud counts instead of data. That is safer, but it is not a mathematical guarantee of privacy.</li>
          <li>The student learns each step’s shared transactions before it scores that step’s payments, so scoring happens in batches per step.</li>
        </ul>
      </section>
    </>
  )
}

const LINES = [['finshield', 'FinShield', '#1b1f24'], ['alone', 'Each bank alone', '#257de0'], ['never_retrained', 'Trained once, never updated', '#a9b0b6']]

function Workload({ data, setup }) {
  const { shares, found } = data.workload
  const [i, setI] = useState(shares.indexOf(data.review_share))
  const all = data.scores[setup].finshield.frauds_after, best = found[setup]
  const x = (v) => 50 + v * 3300, y = (n) => 250 - (n / all) * 225
  const pc = (v) => `${Math.round(v * 100)}%`
  return (
    <div className="two">
      <div>
        <label className="strict">Analysts check the riskiest {pc(shares[i])} of payments<input type="range" min="0" max={shares.length - 1} value={i} onChange={(e) => setI(+e.target.value)} /></label>
        <table><thead><tr><th>Method</th><th className="num">Frauds found after the change</th></tr></thead>
          <tbody>{LINES.map(([m, name]) => <tr key={m} className={m === 'finshield' ? 'ours' : ''}><td>{name}</td><td className="num">{Math.round(best[m][i])} of {Math.round(all)}</td></tr>)}</tbody></table>
        <p className="quiet">To find as many frauds as FinShield does at {pc(shares[i])}, {need(best, shares, i)}</p>
      </div>
      <figure><svg viewBox="0 0 740 295" role="img" aria-label="Frauds found after the change for each share of payments that analysts check">
        {[0, 0.5, 1].map((p) => <g key={p}><line x1="50" x2="715" y1={y(p * all)} y2={y(p * all)} stroke={p ? '#e3e6e8' : '#1b1f24'} /><text x="42" y={y(p * all) + 5} textAnchor="end">{Math.round(p * all)}</text></g>)}
        <line x1={x(shares[i])} x2={x(shares[i])} y1="20" y2="250" stroke="#5b646d" strokeDasharray="4 4" />
        {LINES.map(([m, , color]) => <g key={m}><polyline points={shares.map((v, j) => `${x(v)},${y(best[m][j])}`).join(' ')} fill="none" stroke={color} strokeWidth="2.5" /><circle cx={x(shares[i])} cy={y(best[m][i])} r="5" fill={color} /></g>)}
        {[0.01, 0.05, 0.1, 0.15, 0.2].map((v) => <text key={v} x={x(v)} y="271" textAnchor="middle">{pc(v)}</text>)}
      </svg><figcaption className="legend">{LINES.map(([m, name, color]) => <span key={m}><i className="dot" style={{ background: color }} />{name}</span>)}</figcaption></figure>
    </div>
  )
}

/** How many payments banks working alone must check to find the same number of frauds. */
function need(found, shares, i) {
  const j = found.alone.findIndex((n) => n >= found.finshield[i])
  if (j < 0) return 'banks working alone would have to check more than 20%.'
  return j <= i ? 'banks working alone need no more checks.' : `banks working alone would have to check about ${Math.round(shares[j] * 100)}%.`
}
