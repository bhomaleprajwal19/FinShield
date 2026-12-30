import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, BANK_COLOR, count, downloadFile, pct, riskText, sendFile } from '../api'
import { useAnalyst } from '../auth'
import { Bar, Loading } from '../parts'

const SLUGS = ['aurora', 'borealis', 'cobalt']
const BANK_STATE = { empty: 'needs data', file: 'ready to train', training: 'training', trained: 'ready to send', sent: 'answers sent', offline: 'offline' }
const SERVER_STATE = { waiting: 'waiting for banks', ready: 'ready', working: 'working', done: 'student ready' }

/** The state of the round lives in the service, so all four pages show the same thing. */
function useRound() {
  const [round, setRound] = useState(null)
  const [error, setError] = useState(null)
  const busy = round && (round.server.status === 'working' || round.banks.some((b) => b.status === 'training'))
  useEffect(() => { api('/workflow').then(setRound, setError) }, [])
  useEffect(() => {
    // separate bank programs can stop or come back at any time, so we keep looking
    const every = busy ? 400 : round?.traffic ? 2000 : 0
    if (!every) return
    const timer = setInterval(() => api('/workflow').then(setRound, () => {}), every)
    return () => clearInterval(timer)
  }, [busy, !round?.traffic])
  const act = async (work) => {
    setError(null)
    try { setRound(await work()) } catch (e) { setError(e) }
  }
  return { round, error, act, busy }
}

function useBankRound(bankIndex) {
  const [round, setRound] = useState(null)
  const [error, setError] = useState(null)
  const load = () => api(`/workflow/banks/${bankIndex}/status`).then(setRound, setError)
  const busy = round?.bank?.status === 'training'
  useEffect(() => { load() }, [bankIndex])
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(load, 400)
    return () => clearInterval(timer)
  }, [busy, bankIndex])
  const act = async (work) => {
    setError(null)
    try { setRound(await work()) } catch (e) { setError(e) }
  }
  return { round, error, act, busy }
}

function Rooms({ round, act, busy }) {
  return (
    <div className="rooms central-round-controls">
      <label>We are living in step
        <select value={round.step} disabled={busy} onChange={(e) => act(() => api('/workflow', { step: +e.target.value }))}>
          {Array.from({ length: 15 }, (_, i) => 35 + i).map((s) => <option key={s} value={s}>{s}{s === 43 ? ' (fraud changes)' : ''}</option>)}
        </select>
      </label>
      <button disabled={busy} onClick={() => act(() => api('/workflow', { step: round.step }))}>Start again</button>
    </div>
  )
}

/** Only shown when each bank is its own program: every message that carried data between them and the server. */
function Traffic({ messages }) {
  if (!messages) return null
  return (
    <section>
      <h2>What travelled between the programs</h2>
      <p>Each bank runs as its own program here. This is the list of messages that carried data in this round. Status checks and button presses are not listed.</p>
      {messages.length ? <div className="scroll"><table>
        <thead><tr><th>From</th><th>To</th><th>What</th><th className="num">Size</th></tr></thead>
        <tbody>{messages.map((m, i) => <tr key={i}><td>{m.from}</td><td>{m.to}</td><td>{m.what}</td><td className="num">{m.kb >= 1024 ? `${(m.kb / 1024).toFixed(1)} MB` : `${m.kb} KB`}</td></tr>)}</tbody>
      </table></div> : <p className="quiet">Nothing yet.</p>}
    </section>
  )
}

export function BankRoom() {
  const { session } = useAnalyst()
  const k = session.bank_index
  const { round, error, act, busy } = useBankRound(k)
  const picker = useRef(null)
  const [learn, setLearn] = useState(false)
  const download = (path, filename) => act(async () => { await downloadFile(path, filename); return round })
  if (!round || k < 0) return <Loading error={k < 0 ? new Error('there is no such bank') : error} />
  if (k !== session.bank_index) return <p className="problem" role="alert">Sign in with the {SLUGS[session.bank_index]} bank analyst key to open this bank's training page.</p>
  const b = round.bank, base = `/workflow/banks/${k}`
  if (b.status === 'offline') return (
    <>
      <h1>{b.name} is offline</h1>
      <p className="lead">Its program is not running, so it can neither train nor send. The central server can continue with the other banks.</p>
    </>
  )
  const has = b.status !== 'empty', trained = b.status === 'trained' || b.status === 'sent'
  const choose = (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (file) act(() => sendFile(`${base}/file?name=${encodeURIComponent(file.name)}`, file))
  }
  return (
    <>
      <h1>{b.name} trains its own teacher</h1>
      <p className="lead">Everything on this page happens inside the bank. {b.name} needs {b.delay} time {b.delay === 1 ? 'step' : 'steps'} to confirm a fraud, so in step {round.step} it only knows its cases up to step {b.confirmed_to}.</p>
      {error && <p className="problem" role="alert">{error.message}</p>}
      <ol className="work-steps">
        <li>
          <h2>Add the confirmed cases</h2>
          <p>Use bank-confirmed payments only. The CSV needs a unique transaction ID, payment features, its time step and a fraud label. Payments already in Alerts are kept out; add those outcomes later only after verification.</p>
          <div className="actions">
            <button className="primary" disabled={b.status === 'training'} onClick={() => act(() => api(`${base}/sample`, {}))}>Use the bank's sample file</button>
            <button disabled={b.status === 'training'} onClick={() => picker.current.click()}>Upload a CSV file</button>
            <input ref={picker} type="file" accept=".csv,text/csv" hidden onChange={choose} />
            <button className="link" onClick={() => download(`${base}/sample.csv`, `${SLUGS[k]}_confirmed_cases.csv`)}>Download the sample file</button>
          </div>
          {has && <dl className="facts">
            <div><dt>File</dt><dd>{b.file.name}</dd></div>
            <div><dt>Payments</dt><dd>{count(b.file.rows)}</dd></div>
            <div><dt>Normal</dt><dd>{count(b.file.normal)}</dd></div>
            <div><dt>Fraud</dt><dd>{count(b.file.frauds)}</dd></div>
            <div><dt>Time steps</dt><dd>{b.file.first_step} to {b.file.last_step}</dd></div>
          </dl>}
        </li>
        <li className={has ? '' : 'later'}>
          <h2>Train the teacher</h2>
          <p>The bank trains an XGBoost teacher made of 200 boosted decision trees, each limited to depth 6. Later trees correct earlier mistakes. Recent confirmed cases count more; a case 8 steps old has half the weight of a new one.</p>
          {b.decisions > 0
            ? <label className="tick"><input type="checkbox" checked={learn} onChange={(e) => setLearn(e.target.checked)} /> Include {b.decisions} verified {b.decisions === 1 ? 'outcome' : 'outcomes'} from <Link to="/alerts">Alerts</Link> in this later training cycle</label>
            : b.delay > 1 && <p className="quiet">Analysts can speed this up. If they decide on alerts from {b.confirmed_to + 1 === round.step - 1 ? `step ${round.step - 1}` : `steps ${b.confirmed_to + 1} to ${round.step - 1}`}, the bank can learn from them here before the normal confirmation arrives.</p>}
          <button className="primary" disabled={b.status !== 'file' && b.status !== 'trained'} onClick={() => act(() => api(`${base}/train?with_decisions=${learn && b.decisions > 0}`, {}))}>{trained ? 'Train again' : 'Train'}</button>
          {(b.status === 'training' || trained) && <div className="progress" aria-live="polite"><Bar value={b.trees / 200} color={BANK_COLOR[b.name]} label={`${b.trees} of 200 trees`} /><span>{b.status === 'training' && !b.trees ? 'Taking the practice exam first' : `${b.trees} of 200 trees`}</span></div>}
          {b.error && <p className="problem" role="alert">{b.error}</p>}
          {trained && <>
            <p><b>The teacher is ready.</b> It took {b.seconds} seconds and the model is {count(b.model_kb)} KB.{b.learned_decisions > 0 && ` It also learned from ${b.learned_decisions} verified ${b.learned_decisions === 1 ? 'outcome' : 'outcomes'}.`} <button className="link" onClick={() => download(`${base}/teacher.json`, `${SLUGS[k]}_teacher.json`)}>Download the teacher</button></p>
            {b.exam && <p>Exam: we first trained without steps {b.exam.steps.join(' and ')} and then showed them to the model. By reviewing its {count(b.exam.reviewed)} riskiest of {count(b.exam.payments)} payments, the bank would have found {b.exam.caught} of {b.exam.frauds} frauds.</p>}
          </>}
        </li>
        <li className={trained ? '' : 'later'}>
          <h2>Send its answers to the central server</h2>
          <p>The teacher itself stays in the bank, because a model can give away details of the customers it learned from. The bank sends two small lists instead.</p>
          {trained && (
            <div className="two letter">
              <div><h3>1. The teacher's answers on {count(b.answers)} shared payments</h3>
                <table><thead><tr><th>Shared payment</th><th className="num">Chance of fraud</th></tr></thead>
                  <tbody>{b.letter.answers.map((a) => <tr key={a.transaction_id}><td>{a.transaction_id}</td><td className="num">{pct(a.risk, 1)}</td></tr>)}</tbody></table>
                <p className="quiet">The last five of the list.</p></div>
              <div><h3>2. How many frauds it confirmed</h3>
                <table><thead><tr><th>Time step</th><th className="num">Frauds</th></tr></thead>
                  <tbody>{b.letter.frauds.slice(-5).map((f) => <tr key={f.step}><td>{f.step}</td><td className="num">{f.step > b.file.last_step && !f.count ? 'not known yet' : f.count}</td></tr>)}</tbody></table>
                <p className="quiet">The newest five steps.</p></div>
            </div>
          )}
          <p><b>Never sent:</b> customer payments, fraud labels, the teacher model.</p>
          <button className="primary" disabled={b.status !== 'trained'} onClick={() => act(() => api(`${base}/send`, {}))}>{b.status === 'sent' ? 'Sent' : 'Send'}</button>
          {b.status === 'sent' && <p className="quiet">Your teacher contribution has been sent to the central server.</p>}
        </li>
      </ol>
      <p className="quiet">The full system also trains a second, slower teacher in each bank (GraphSAGE and Transformer). It needs several minutes, so this live page leaves it out. The Results page includes it.</p>
    </>
  )
}

const METHODS = [['alone', 'Each bank alone'], ['equal', 'Together, every bank counts the same'], ['finshield', 'FinShield']]
const n2 = (v) => v.toFixed(2)

export function ServerRoom() {
  const { round, error, act, busy } = useRound()
  const [pick, setPick] = useState(1)
  if (!round) return <Loading error={error} />
  const { server, banks } = round, r = server.result
  const sent = banks.filter((b) => b.status === 'sent').length
  const online = banks.filter((b) => b.status !== 'offline').length
  const canBlend = online >= 2 && sent === online
  const e = r?.examples[pick]
  return (
    <>
      <Rooms {...{ round, act, busy }} />
      <h1>Federation</h1>
      <p className="lead">It never sees a customer payment or a fraud label. It only has the banks' answers on the shared payments and their fraud counts.</p>
      {(error || server.error) && <p className="problem" role="alert">{error?.message ?? server.error}</p>}
      <table className="inbox">
        <thead><tr><th>Bank</th><th>Answers</th><th className="num">Knows its frauds up to</th></tr></thead>
        <tbody>{banks.map((b) => <tr key={b.name}><td>{b.name}</td><td>{b.status === 'offline' ? 'Offline' : b.status === 'sent' ? `${count(b.answers)} received` : 'Not sent yet'}</td><td className="num">step {b.confirmed_to}</td></tr>)}</tbody>
      </table>
      <button className="primary" disabled={!canBlend || busy} onClick={() => act(() => api('/workflow/server', {}))}>{server.status === 'working' ? 'Working…' : r ? 'Run again' : 'Blend the answers and train the student'}</button>
      <p className="stage" aria-live="polite">{server.stage ? `${server.stage}…` : online < 2 ? 'At least two banks must be online.' : !canBlend ? `${sent} of ${online} banks have sent their answers.` : online < 3 ? 'A bank is offline. The server continues without it.' : ''}</p>

      {r && <>
        {r.offline.length > 0 && <p className="problem">This result was made without {r.offline.join(' and ')}: offline, so trust 0, and its payments are not in the exam.</p>}
        <section>
          <h2>1. Which bank do we trust now?</h2>
          <p className="formula">points = frauds confirmed × ½<sup>age ÷ 2</sup>, added up over all steps<br />trust = the bank's points ÷ the points of all banks</p>
          <div className="scroll"><table>
            <thead><tr><th>Time step</th>{r.trust.steps.map((s) => <th className="num" key={s}>{s}</th>)}<th className="num">Points</th><th>Trust</th></tr></thead>
            <tbody>
              <tr className="quiet"><td>One fraud counts</td>{r.trust.factors.map((f, i) => <td className="num" key={i}>{n2(f)}</td>)}<td /><td /></tr>
              {r.trust.banks.map((t, k) => (
                <tr key={k}><td>{banks[k].name}{t.offline && ' (offline)'}</td>{t.frauds.map((f, i) => <td className="num" key={i}>{t.offline || (r.trust.steps[i] > banks[k].confirmed_to && !f) ? '–' : f}</td>)}<td className="num">{t.points.toFixed(1)}</td>
                  <td><div className="barcell"><Bar value={t.trust} color={BANK_COLOR[banks[k].name]} /><b>{pct(t.trust)}</b></div></td></tr>))}
            </tbody>
          </table></div>
          <p className="quiet">A dash means the bank has not confirmed that step yet. Points also include older steps, which count very little.</p>
        </section>

        <section>
          <div className="row"><h2>2. How much does each bank count for one payment?</h2>
            <label>Shared payment <select value={pick} onChange={(ev) => setPick(+ev.target.value)}>{r.examples.map((x, i) => <option key={i} value={i}>{x.transaction_id}: {x.kind.toLowerCase()}</option>)}</select></label>
          </div>
          <p className="formula">confidence = | 2 × answer − 1 |<br />weight = trust × e<sup>confidence</sup>, then scaled so that the three weights add up to 100%</p>
          <div className="scroll"><table className="work">
            <thead><tr><th>Bank</th><th className="num">Its answer</th><th className="num">Confidence</th><th className="num">Trust</th><th className="num">Weight</th><th className="num">Answer × weight</th></tr></thead>
            <tbody>
              {banks.map((b, k) => e.answers[k] === null ? <tr key={b.name} className="quiet"><td>{b.name}</td><td colSpan="5">offline</td></tr> : <tr key={b.name}><td>{b.name}</td><td className="num">{pct(e.answers[k], 1)}</td><td className="num">{n2(e.confidence[k])}</td><td className="num">{pct(r.trust.banks[k].trust, 1)}</td><td className="num">{pct(e.weights[k], 1)}</td><td className="num">{pct(e.answers[k] * e.weights[k], 1)}</td></tr>)}
              <tr className="ours"><td colSpan="5">The server's answer (a plain average would say {riskText(e.equal)})</td><td className="num">{pct(e.blend, 1)}</td></tr>
            </tbody>
          </table></div>
        </section>

        <section>
          <h2>3. What should the student study most?</h2>
          <p className="formula">importance = (1 + 4 × server's answer) × (1 + 8 × disagreement) × ½<sup>age ÷ 4</sup></p>
          <div className="scroll"><table className="work">
            <thead><tr><th>Shared payment</th><th className="num">Looks like fraud</th><th className="num">Banks disagree</th><th className="num">Is recent</th><th className="num">Counts as much as</th></tr></thead>
            <tbody>{[...r.examples].sort((a, b) => b.times - a.times).map((x) => (
              <tr key={x.transaction_id}><td>{x.kind}<br /><span className="quiet">{x.transaction_id}, step {x.step}</span></td><td className="num">× {n2(x.fraud_factor)}</td><td className="num">× {n2(x.dispute_factor)}</td><td className="num">× {n2(x.recent_factor)}</td><td className="num"><b>{x.times} {x.times === 1 ? 'lesson' : 'lessons'}</b></td></tr>))}</tbody>
          </table></div>
          <p className="quiet">Disagreement is the standard deviation of the three answers. These are real payments, picked because they are extreme cases of each kind.</p>
        </section>

        <section>
          <h2>4. Train the student and give it to the banks</h2>
          <p>The student studied {count(r.shared)} shared payments and {count(r.practice)} practice payments. The server makes practice payments by mixing two important shared ones, and the banks' teachers answer them. The finished student is {count(r.student_kb)} KB, and every bank gets the same copy.</p>
          <p className="formula">risk at a bank = trust × its own teacher + (1 − trust) × the student</p>
        </section>

        <section>
          <h2>5. Did it help in step {round.step}?</h2>
          <p>The banks' {count(r.exam.payments)} payments of step {round.step} held {r.exam.frauds} frauds. Analysts review the {r.exam.reviewed} riskiest.</p>
          <div className="scroll"><table>
            <thead><tr><th>Method</th><th>Frauds found</th><th className="num">PR-AUC</th></tr></thead>
            <tbody>{METHODS.map(([m, name]) => { const s = r.exam.methods[m], best = Math.min(r.exam.frauds, r.exam.reviewed); return (
              <tr key={m} className={m === 'finshield' ? 'ours' : ''}><td>{name}</td><td><div className="barcell wide"><Bar value={s.caught / best} color={m === 'finshield' ? '#1b1f24' : '#a7afb6'} /><b>{s.caught} of {r.exam.frauds}</b></div></td><td className="num">{s.pr_auc === null ? '–' : s.pr_auc.toFixed(3)}</td></tr>) })}</tbody>
          </table></div>
          <p className="quiet">This is one step. The <Link to="/admin/trust">Trust and Contributions</Link> page has the saved comparisons over all steps and data splits.</p>
        </section>
      </>}
      <Traffic messages={round.traffic} />
    </>
  )
}
