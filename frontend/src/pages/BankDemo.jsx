import { useState } from 'react'
import { api, DECISION, pct, riskText, useApi } from '../api'
import { Links, Loading, Reasons, Why } from '../parts'

const MESSAGE = {
  approve: ['Payment sent', 'Your payment went through.'],
  check: ['One more check', 'Please enter the code we sent to your phone.'],
  hold: ['Payment on hold', 'We are checking this payment and will contact you soon.'],
}

export default function BankDemo() {
  const { data: menu, error } = useApi('/transactions')
  const [pick, setPick] = useState(0)
  const [answer, setAnswer] = useState(null)
  const [state, setState] = useState('ready') // ready, sending, failed
  if (!menu) return <Loading error={error} />
  const tx = menu[pick]
  const choose = (i) => { setPick(i); setAnswer(null); setState('ready') }
  const pay = async () => {
    setState('sending')
    try { setAnswer(await api('/score', { transaction_id: tx.transaction_id })); setState('ready') } catch { setState('failed') }
  }
  return (
    <>
      <h1>What happens when a customer pays</h1>
      <p className="lead">The bank keeps its own app. It adds one call to FinShield before it approves a payment.</p>
      <div className="demo">
        <section className="till">
          <h2>{tx.bank}</h2>
          <label>Payment
            <select value={pick} onChange={(e) => choose(+e.target.value)}>
              {menu.map((m, i) => <option key={m.transaction_id} value={i}>{m.bank}: {m.transaction_id}</option>)}
            </select>
          </label>
          <dl><dt>Transaction</dt><dd>{tx.transaction_id}</dd><dt>Time step</dt><dd>{tx.step}</dd></dl>
          <button className="primary" onClick={pay} disabled={state === 'sending'}>{state === 'sending' ? 'Checking…' : 'Pay'}</button>
          <div className="receipt" aria-live="polite">
            {state === 'failed' && <p>The bank could not reach FinShield. Is the service running?</p>}
            {answer && <><h3>{MESSAGE[answer.decision][0]}</h3><p>{MESSAGE[answer.decision][1]}</p></>}
          </div>
          <p className="quiet">Payments are real Bitcoin transactions from the test data. The dataset hides amounts and names, so none are shown.</p>
        </section>

        <section>
          <h2>Behind the counter</h2>
          <ol className="steps">
            <li><h3>The bank asks</h3><pre>{`POST /api/score\n{ "transaction_id": ${tx.transaction_id} }`}</pre></li>
            <li className={answer ? '' : 'later'}>
              <h3>FinShield answers</h3>
              {answer
                ? <pre>{`{ "risk": ${answer.risk},\n  "student": ${answer.student},\n  "own_teacher": ${answer.own_teacher},\n  "decision": "${answer.decision}",\n  "reasons": [ ${answer.reasons.length} items ],\n  "model": "${answer.model}" }`}</pre>
                : <p>Press Pay to see the answer.</p>}
            </li>
            <li className={answer ? '' : 'later'}>
              <h3>The bank acts</h3>
              {answer
                ? <p><b>{DECISION[answer.decision]}.</b> {answer.own_teacher !== null && <>The shared student says {riskText(answer.student)} and the bank's own teacher says {riskText(answer.own_teacher)}. The own teacher counts {pct(answer.own_share)}, because that is how much {answer.bank} is trusted in step {answer.step}. Together that is {riskText(answer.risk)}. </>}This bank checks payments from {pct(answer.limits.check, 1)} risk and holds payments from {pct(answer.limits.hold, 1)}.</p>
                : <p>Payments with 50% risk or more are held, and from 20% they get an extra check. If fraud has just changed and all risks are low, the riskiest 5% are held anyway.</p>}
            </li>
          </ol>
        </section>
      </div>
      {answer && (
        <div className="two">
          <section><Why answer={answer} /><h2>What moved the score</h2><Reasons items={answer.reasons} /><p className="quiet">0 is average for this dataset. A value of +3 is far above average.</p></section>
          <section><h2>Who it is linked to</h2><Links center={answer} linked={answer.linked} total={answer.links_total} /></section>
        </div>
      )}
      <section>
        <h2>What a bank installs</h2>
        <table>
          <thead><tr><th>Part</th><th>Where it runs</th><th>What it does</th><th>What leaves the bank</th></tr></thead>
          <tbody>
            <tr><td>Scoring service</td><td>Inside the bank</td><td>Holds the small student and the bank's own teacher, and answers each payment</td><td>Nothing</td></tr>
            <tr><td>Training program</td><td>Inside the bank</td><td>Trains the bank's teachers when new fraud cases are confirmed</td><td>Predictions on shared transactions, and how many frauds it confirmed per step</td></tr>
          </tbody>
        </table>
        <p className="quiet">In this project all three banks and the server run on one computer.</p>
      </section>
    </>
  )
}
