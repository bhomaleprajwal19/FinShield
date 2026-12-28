import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BANK_COLOR, pct, riskText, useApi } from '../api'
import { Bar, Loading } from '../parts'

const NOVELTIES = [
  ['Trust the bank with recent experience', 'A bank earns trust from the frauds it has confirmed recently. A fraud confirmed two steps ago counts half as much as one confirmed now. If a bank is slow to confirm, its trust falls by itself.', 'Temporal-aware teacher selection', 'bank_trust'],
  ['Weigh every transaction separately', 'For each transaction, a bank that is sure of its answer gets a little more weight than a bank that is guessing.', 'Transaction-level adaptive weighting', 'transaction_weights'],
  ['Teach the student the hard cases', 'Fraud-like, disputed and recent transactions count more in training. We also mix shared transactions into new practice questions around those cases.', 'Fraud-aware knowledge distillation', 'lesson_importance'],
  ['Catch a bank that lies', 'An auditor opens a few reported frauds in every round. The more trust a bank gains by lying, the sooner it is caught. Then its trust is zero.', 'Audited trust', 'catch_chance'],
]

export default function HowItWorks() {
  const { data, error } = useApi('/examples')
  const [chosen, setChosen] = useState(null)
  if (!data) return <Loading error={error} />
  // start with the fraud where the two methods disagree most
  const order = data.items.map((e, i) => i).sort((a, b) => gain(data.items[b]) - gain(data.items[a]))
  const index = chosen ?? order[0]
  const e = data.items[index]
  return (
    <>
      <h1>How three banks decide together</h1>
      <p className="lead">
        Fraud keeps changing, and some banks notice sooner than others. FinShield asks every bank for its opinion,
        trusts the one with the most recent experience, and teaches the result to one small model.
      </p>

      <Flow />

      <section>
        <div className="row">
          <h2>One real transaction, worked out</h2>
          <label>Transaction{' '}
            <select value={index} onChange={(ev) => setChosen(+ev.target.value)}>
              {data.items.map((x, i) => <option key={x.tx_id} value={i}>{x.tx_id} (step {x.step}, {x.fraud ? 'fraud' : 'normal'})</option>)}
            </select>
          </label>
        </div>
        <p>This is a shared transaction, so all banks may see it. Nobody tells the server whether it is fraud. It has to work that out from three answers.</p>
        <div className="scroll"><table className="work">
          <thead>
            <tr><th>Bank</th><th>Its answer: chance of fraud</th><th className="num">Frauds confirmed in the last 6 steps</th><th>Weight for this transaction</th><th className="num">Answer × weight</th></tr>
          </thead>
          <tbody>
            {data.banks.map((b, k) => (
              <tr key={b}>
                <td>{b}</td>
                <td><div className="barcell"><Bar value={e.answers[k]} color={BANK_COLOR[b]} /><b>{riskText(e.answers[k])}</b></div></td>
                <td className="num">{e.frauds_confirmed[k]}</td>
                <td><div className="barcell"><Bar value={e.weights[k]} color="#7b858f" /><b>{pct(e.weights[k])}</b></div></td>
                <td className="num">{pct(e.answers[k] * e.weights[k], 1)}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
        <div className="verdicts">
          <div><span>If every bank counted the same</span><strong>{pct(e.equal)}</strong></div>
          <div><span>FinShield's answer</span><strong>{pct(e.finshield)}</strong></div>
          <div><span>What it really was</span><strong className={e.fraud ? 'fraud' : ''}>{e.fraud ? 'Fraud' : 'Normal'}</strong></div>
        </div>
        <p className="quiet">These examples were picked because the banks disagree. They explain the method; the Results page shows how well it works on all test transactions.</p>
      </section>

      <section>
        <h2>What is new</h2>
        <p>The page <Link to="/research">Our research</Link> lets you try each idea and shows how much it helps.</p>
        <div className="three">
          {NOVELTIES.map(([title, text, slide, fn]) => (
            <article key={fn}><h3>{title}</h3><p>{text}</p><p className="quiet">On the slides: {slide}<br />In the code: <code>{fn}</code> in <code>ml/trust.py</code></p></article>
          ))}
        </div>
      </section>
    </>
  )
}

const gain = (e) => (e.fraud ? e.finshield - e.equal : -1)

function Flow() {
  return (
    <figure className="flow">
      <svg viewBox="0 0 1000 270" role="img" aria-label="Banks send predictions to the server, the server trains the student, the student scores payments, and confirmed cases return to the banks">
        <defs><marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#5b646d" /></marker></defs>
        <g fill="none" stroke="#5b646d" strokeWidth="1.5">
          <path d="M232 40H300V96H336" markerEnd="url(#tip)" /><path d="M232 110H336" markerEnd="url(#tip)" /><path d="M232 180H300V124H336" markerEnd="url(#tip)" />
          <path d="M596 110H656" markerEnd="url(#tip)" /><path d="M828 158V240H120V212" markerEnd="url(#tip)" strokeDasharray="5 4" />
        </g>
        {[['Aurora Bank', 10], ['Borealis Credit', 80], ['Cobalt Trust', 150]].map(([b, y]) => (
          <g key={b}><rect x="8" y={y} width="224" height="60" fill="#fff" stroke="#1b1f24" /><rect x="8" y={y} width="7" height="60" fill={BANK_COLOR[b]} />
            <text x="28" y={y + 26} className="big">{b}</text><text x="28" y={y + 46}>trains on its own customers</text></g>
        ))}
        <rect x="336" y="58" width="260" height="104" fill="#1b1f24" />
        <text x="354" y="88" className="big" fill="#fff">Server</text><text x="354" y="112" fill="#fff">decides whom to trust now and</text><text x="354" y="132" fill="#fff">blends the answers into one</text>
        <rect x="656" y="70" width="336" height="88" fill="#fff" stroke="#1b1f24" />
        <text x="674" y="96" className="big">Small student model</text><text x="674" y="120">checks payments at every bank,</text><text x="674" y="142">together with the bank's own teacher</text>
        <text x="340" y="46">predictions only, no customer data</text>
        <text x="330" y="260">confirmed frauds go back to each bank, and the next step begins</text>
      </svg>
    </figure>
  )
}
