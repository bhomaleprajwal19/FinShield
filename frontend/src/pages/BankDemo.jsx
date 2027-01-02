import { useState } from 'react'
import { api, DECISION, pct, riskText, useApi } from '../api'
import { FlagReasons, Loading } from '../parts'

const MESSAGE = {
  approve: ['Approved', 'The bank can complete the payment.'],
  check: ['Verification requested', 'The bank can ask the customer for another check.'],
  hold: ['Held for review', 'The bank can pause the payment for an analyst.'],
}

export default function BankDemo() {
  const { data: menu, error } = useApi('/transactions')
  const [pick, setPick] = useState(0)
  const [answer, setAnswer] = useState(null)
  const [state, setState] = useState('ready')
  if (!menu) return <Loading error={error} />
  const tx = menu[pick]
  const choose = (i) => { setPick(i); setAnswer(null); setState('ready') }
  const pay = async () => {
    setState('sending')
    try { setAnswer(await api('/score', { transaction_id: tx.transaction_id })); setState('ready') } catch { setState('failed') }
  }
  return <>
    <h1>One payment</h1>
    <p className="lead">See how a bank checks a payment with FinShield before deciding what to do.</p>
    <section className="till payment-start">
      <h2>1. Customer starts a payment</h2>
      <label>Example bank payment<select value={pick} onChange={(e) => choose(+e.target.value)}>
        {menu.map((m, i) => <option key={m.transaction_id} value={i}>{m.bank} · {m.payment_id}</option>)}
      </select></label>
      <div className="overview-grid payment-overview">
        <div><span>Bank</span><b>{tx.bank}</b></div>
        <div><span>Payment ID</span><b>{tx.payment_id}</b></div>
        <div><span>Amount</span><b>{tx.amount == null ? 'Not available' : tx.amount.toFixed(2)}</b></div>
        <div><span>Channel</span><b>{tx.channel}</b></div>
      </div>
      <button className="primary" onClick={pay} disabled={state === 'sending'}>{state === 'sending' ? 'Checking…' : 'Pay'}</button>
      {state === 'failed' && <p className="problem">The bank could not reach FinShield. Check that the service is running.</p>}
    </section>

    <section className="payment-stage">
      <h2>2. Bank asks FinShield to assess risk</h2>
      <p>When you press Pay, the bank sends this payment ID to <code>POST /api/score</code>.</p>
      {answer && <div className="prediction-grid">
        <div><span>Shared student prediction</span><b>{riskText(answer.student)}</b></div>
        <div><span>Bank teacher prediction</span><b>{answer.own_teacher == null ? 'Unavailable' : riskText(answer.own_teacher)}</b></div>
        <div><span>Teacher weight</span><b>{answer.own_teacher == null ? '0%' : pct(answer.own_share)}</b></div>
        <div className="prediction-final"><span>Final combined risk</span><b>{riskText(answer.risk)}</b></div>
      </div>}
      {answer && <p className="quiet">The bank teacher’s share and the shared student’s share are combined using FinShield’s existing trust weight.</p>}
    </section>

    <section className="payment-stage">
      <h2>3. Bank receives the result and acts</h2>
      {!answer ? <p>Press Pay to see the risk result and the bank’s decision.</p> : <>
        <div className={`receipt ${answer.decision}`}><h3>{MESSAGE[answer.decision][0]}</h3><p>{MESSAGE[answer.decision][1]}</p><b>{DECISION[answer.decision]} · {riskText(answer.risk)} risk</b></div>
        <p>Check threshold: {pct(answer.limits.check, 1)}. Hold threshold: {pct(answer.limits.hold, 1)}. Below the check threshold the bank can approve; above it, the bank checks or holds.</p>
        <FlagReasons items={answer.why_flagged} />
        <details className="technical-details"><summary>Technical details</summary><pre>{JSON.stringify({transaction_id: answer.transaction_id, risk: answer.risk, student: answer.student, own_teacher: answer.own_teacher, own_share: answer.own_share, decision: answer.decision, limits: answer.limits}, null, 2)}</pre></details>
      </>}
    </section>

    <section className="payment-stage">
      <h2>What a participating bank connects</h2>
      <p>The bank keeps its payment system and local teacher. Before completing a payment, it calls FinShield with the payment ID or transaction features. FinShield returns the student prediction, bank teacher prediction, combined risk and decision. The bank then approves, verifies or holds the payment.</p>
    </section>
  </>
}
