import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, BANK_COLOR, count, DECISION, pct, riskText, useApi } from '../api'
import { useAnalyst } from '../auth'
import { Bar, FlagReasons } from '../parts'

const STEPS = Array.from({ length: 15 }, (_, i) => 35 + i)
const BANKS = Object.keys(BANK_COLOR)

/** The test payments of one step, from all three banks, in a random order: the order in which they "arrive". */
async function queueOf(step, bank) {
  const list = await api(`/payments?bank=${bank}&step=${step}`)
  const all = list.payments.map((p) => p.transaction_id)
  for (let i = all.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [all[i], all[j]] = [all[j], all[i]]
  }
  return all
}

export default function Home() {
  const { session } = useAnalyst()
  const [step, setStep] = useState(42)
  const [running, setRunning] = useState(false)
  const [feed, setFeed] = useState([])
  const [total, setTotal] = useState({ done: 0, hold: 0, check: 0, ms: 0 })
  const [open, setOpen] = useState(null)
  const [error, setError] = useState(null)
  const [alerts, setAlerts] = useState([])
  const queue = useRef([])
  const { data: results } = useApi('/results')
  const { data: dataset } = useApi('/dataset')
  const [round, setRound] = useState(null)
  // banks that run as their own programs can stop or come back at any time
  useEffect(() => {
    const look = () => api('/workflow').then(setRound, () => {})
    look()
    const timer = setInterval(look, 3000)
    return () => clearInterval(timer)
  }, [])

  const loadAlerts = () => api('/alerts').then(setAlerts, setError)
  useEffect(() => { loadAlerts() }, [])

  // one payment at a time: the next is sent only after the last one has been answered
  useEffect(() => {
    if (!running) return
    let live = true, timer
    const next = async () => {
      try {
        if (!queue.current.length) queue.current = await queueOf(step, session.bank_index)
        if (!live) return
        const a = await api('/score', { transaction_id: queue.current.pop() })
        if (!live) return
        setFeed((f) => [{ ...a, at: new Date() }, ...f].slice(0, 12))
        setTotal((t) => ({ done: t.done + 1, hold: t.hold + (a.decision === 'hold'), check: t.check + (a.decision === 'check'), ms: t.ms + a.answer_ms }))
        if (a.decision !== 'approve') loadAlerts()
        setError(null)
        timer = setTimeout(next, 800)
      } catch (e) { setError(e); setRunning(false) }
    }
    next()
    return () => { live = false; clearTimeout(timer) }
  }, [running, step, session])

  const change = (s) => { queue.current = []; setStep(s); setFeed([]); setOpen(null); setTotal({ done: 0, hold: 0, check: 0, ms: 0 }) }
  const shown = open ?? feed[0]
  const trust = dataset?.synthetic ? null : results?.trust[results.main_setup].find((h) => h.step === step)?.trust
  const online = round ? round.banks.filter((b) => b.status !== 'offline').length : null
  const waiting = alerts.filter((a) => !a.verdict).length
  return (
    <>
      <div className="row">
        <h1>Fraud operations</h1>
        <div className="toolbar">
          <label>Time step <select value={step} onChange={(e) => change(+e.target.value)}>{STEPS.map((s) => <option key={s} value={s}>{s}</option>)}</select></label>
          <button className="primary" onClick={() => setRunning(!running)}>{running ? 'Pause stream' : 'Start payment stream'}</button>
        </div>
      </div>
      <p className="quiet">The stream replays {session.bank} transactions from the {dataset?.dataset ?? 'selected dataset'} through the scoring service, one at a time.</p>
      {error && <p className="problem" role="alert">{error.message}</p>}

      <div className="tiles">
        <div><span>Payments scored</span><strong>{count(total.done)}</strong></div>
        <div className="bad"><span>Held for an analyst</span><strong>{total.hold}</strong></div>
        <div className="warn"><span>Extra checks</span><strong>{total.check}</strong></div>
        <div><span>Average scoring time</span><strong>{total.done ? `${(total.ms / total.done).toFixed(1)} ms` : '–'}</strong></div>
        <div><span>Alerts waiting</span><strong><Link to="/alerts">{waiting}</Link></strong></div>
        <div className="good"><span>Participating banks online</span><strong>{online === null ? '–' : `${online} of 3`}</strong></div>
      </div>

      <div className="dash">
        <section>
          <div className="row"><h2>Live transactions</h2>{running && <span className="live">Streaming</span>}</div>
          {!feed.length ? <p className="quiet">Press <b>Start payment stream</b> to send payments to the service.</p> : (
            <div className="scroll"><table className="pick">
              <thead><tr><th>Time</th><th>Transaction</th><th>Bank</th><th>Risk</th><th>Top reason</th><th>Decision</th></tr></thead>
              <tbody>{feed.map((a) => (
                <tr key={a.transaction_id + '-' + a.at.getTime()} className={shown?.transaction_id === a.transaction_id ? 'on' : ''}>
                  <td className="quiet">{a.at.toLocaleTimeString('en-GB')}</td>
                  <td><button className="link" onClick={() => setOpen(a)}>{a.transaction_id}</button></td>
                  <td><i className="dot" style={{ background: BANK_COLOR[a.bank] }} />{a.bank.split(' ')[0]}</td>
                  <td><div className="barcell"><Bar value={a.risk} color={a.decision === 'hold' ? '#d92d20' : a.decision === 'check' ? '#dc8a0b' : '#98a2b3'} /><span>{riskText(a.risk)}</span></div></td>
                  <td>{a.decision !== 'approve' ? (a.why_flagged?.[0] ?? 'Unusual Transaction Pattern') : '—'}</td>
                  <td><span className={`pill ${a.decision}`}>{a.decision === 'hold' ? 'Hold' : a.decision === 'check' ? 'Check' : 'Approve'}</span></td>
                </tr>))}</tbody>
            </table></div>
          )}
        </section>

        <div>
          <section>
            <h2>Bank network</h2>
            {BANKS.map((b, k) => {
              const status = round?.banks[k].status
              return (
                <div className="trust" key={b}>
                  <div className="row"><span><i className="dot" style={{ background: BANK_COLOR[b] }} />{b}</span><span className={`pill ${status === 'offline' ? 'hold' : 'approve'}`}>{status === 'offline' ? 'Offline' : 'Online'}</span></div>
                  {trust && <><Bar value={trust[k]} color={BANK_COLOR[b]} /><span className="quiet">Trust in step {step}: {pct(trust[k])}</span></>}
                </div>)
            })}
            <Link to="/train/aurora">Open training</Link>
          </section>
          <section>
            <h2>Selected transaction</h2>
            {!shown ? <p className="quiet">Nothing scored yet.</p> : <>
              <p><b>{shown.transaction_id}</b>, {shown.bank}. Risk {riskText(shown.risk)}: {DECISION[shown.decision].toLowerCase()}.</p>
              <FlagReasons items={shown.why_flagged} />
            </>}
          </section>
        </div>
      </div>
    </>
  )
}
