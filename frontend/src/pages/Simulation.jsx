import { useEffect, useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { BANK_COLOR, pct, useApi } from '../api'
import { Bar, Loading } from '../parts'

const METHODS = [
  ['finshield', 'FinShield', '#1b1f24', undefined, 4],
  ['alone', 'Each bank independently', '#16805d', undefined, 2],
  ['equal', 'Equal teacher weights', '#6a4ce2', '5 4', 2],
  ['never_retrained', 'Trained once, no updates', '#8a939b', '2 4', 2],
]
const FIRST = 35, LAST = 49

export default function Simulation() {
  const { data, error } = useApi('/results')
  const [setup, setSetup] = useState(null)
  const [step, setStep] = useState(LAST)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => (step < LAST ? setStep(step + 1) : setPlaying(false)), step === data?.shift_step ? 2400 : 1000)
    return () => clearTimeout(timer)
  }, [playing, step, data])
  if (!data) return <Loading error={error} />

  const key = setup ?? data.main_setup
  const delays = key.split('-').map(Number)
  const runs = data.steps[key]
  const now = data.trust[key].find((h) => h.step === step)
  const at = (method, stage) => runs[method].find((r) => r.step === stage)
  const rows = runs.finshield.map((r) => ({
    step: r.step,
    ...Object.fromEntries(METHODS.map(([method]) => [method, r.step <= step && r.frauds ? at(method, r.step).caught / r.frauds : null])),
  }))
  const caught = (method, from) => runs[method].filter((r) => r.step >= from && r.step <= step).reduce((n, r) => n + r.caught, 0)
  const total = (from) => runs.finshield.filter((r) => r.step >= from && r.step <= step).reduce((n, r) => n + r.frauds, 0)
  const watch = data.watch[key].find((w) => w.step === step)
  const detected = watch.banks.some((bank) => bank.warning)
  const play = () => { if (step === LAST) setStep(FIRST); setPlaying(!playing) }

  return <>
    <h1>Fraud Pattern Evolution</h1>
    <p className="lead">Follow transaction activity through 15 stages. The fraud pattern changes at stage 43; compare how four approaches catch fraud before and after that change.</p>
    <div className="controls">
      <button className="primary" onClick={play}>{playing ? 'Pause' : step === LAST ? 'Play from start' : 'Play'}</button>
      <label className="grow">Transaction activity stage {step} of {LAST}
        <input type="range" min={FIRST} max={LAST} value={step} onChange={(e) => { setPlaying(false); setStep(+e.target.value) }} />
      </label>
      <label>Bank confirmation setup
        <select value={key} onChange={(e) => setSetup(e.target.value)}>{Object.entries(data.setups).map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select>
      </label>
    </div>
    <p className={`now${step >= data.shift_step ? ' changed' : ''}`} aria-live="polite">
      {step < data.shift_step ? `Step ${data.shift_step} is where the simulated fraud pattern will change.` : step === data.shift_step ? `Step ${data.shift_step}: the simulated fraud pattern changes here.` : `The pattern changed at step ${data.shift_step}; banks are confirming later cases now.`}
    </p>
    <div className="sim">
      <section>
        <h2>Bank Teacher Model Weights</h2>
        <p className="quiet">Each percentage is how much that bank’s recent confirmed-fraud experience weighs in the shared answer.</p>
        {data.banks.map((bank, i) => <div className="trust" key={bank}>
          <div className="row"><span>{bank}</span><b>{pct(now.trust[i])}</b></div>
          <Bar value={now.trust[i]} color={BANK_COLOR[bank]} label={`${bank} model weight ${pct(now.trust[i])}`} />
          <span className="quiet">Labels confirmed through stage {now.confirmed_to[i]} · {delays[i]} stage delay</span>
        </div>)}
      </section>
      <section>
        <h2>Fraud catch rate by stage</h2>
        <div className="legend">{METHODS.map(([method, name, color, dash, width]) => <span key={method}><svg width="30" height="8" aria-hidden="true"><line x1="0" x2="30" y1="4" y2="4" stroke={color} strokeWidth={width} strokeDasharray={dash} /></svg>{name}</span>)}</div>
        <ResponsiveContainer width="100%" height={390}>
          <LineChart data={rows} margin={{ top: 24, right: 20, left: 4, bottom: 6 }}>
            <CartesianGrid vertical={false} stroke="#e3e6e8" />
            <XAxis dataKey="step" type="number" domain={[FIRST, LAST]} ticks={[35, 37, 39, 41, 43, 45, 47, 49]} tickLine={false} stroke="#5b646d" />
            <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v) => pct(v)} axisLine={false} tickLine={false} stroke="#5b646d" />
            <Tooltip labelFormatter={(s) => `Stage ${s}`} formatter={(v, name, item) => { const row = at(item.dataKey, item.payload.step); return [`${row.caught} of ${row.frauds} frauds caught`, name] }} />
            <ReferenceLine x={data.shift_step} stroke="#c0392b" label={{ value: 'Pattern change', position: 'top', fill: '#a93226', fontSize: 13 }} />
            {METHODS.map(([method, name, color, dash, width]) => <Line key={method} dataKey={method} name={name} stroke={color} strokeWidth={width} strokeDasharray={dash} dot={method === 'finshield' ? { r: 3, fill: color } : false} isAnimationActive={false} connectNulls />)}
          </LineChart>
        </ResponsiveContainer>
      </section>
    </div>
    <section className="watch">
      <div className="row"><h2>Change monitoring</h2><span className={`pill ${detected ? 'hold' : 'approve'}`}>{detected ? 'Teacher warning detected' : 'No teacher warning'}</span></div>
      <p>The synthetic pattern shift occurs at stage {data.shift_step}. A teacher warning appears when a bank misses more than half of at least five frauds it later confirms.</p>
      <table><thead><tr><th>Bank</th><th>Confirmed frauds</th><th>Teacher caught before confirmation</th><th>Status</th></tr></thead>
        <tbody>{watch.banks.map((bank, i) => <tr key={i}><td>{data.banks[i]}</td><td>{bank.frauds}</td><td>{bank.frauds ? `${bank.seen} of ${bank.frauds}` : '—'}</td><td>{bank.warning ? 'Warning' : 'No warning'}</td></tr>)}</tbody>
      </table>
    </section>
    <section>
      <h2>Frauds caught so far</h2>
      <p className="quiet">Counts show frauds ranked in the riskiest 5% of transactions for each stage, in this saved data split.</p>
      <table><thead><tr><th>Method</th><th className="num">Stages 35–{step}</th><th className="num">Since pattern change</th></tr></thead>
        <tbody>{METHODS.map(([method, name]) => <tr key={method} className={method === 'finshield' ? 'ours' : ''}><td>{name}</td><td className="num">{caught(method, FIRST)}</td><td className="num">{step >= data.shift_step ? caught(method, data.shift_step) : '—'}</td></tr>)}
          <tr className="quiet"><td>Frauds in these stages</td><td className="num">{total(FIRST)}</td><td className="num">{step >= data.shift_step ? total(data.shift_step) : '—'}</td></tr>
        </tbody>
      </table>
      <p className="quiet">Each bank independently uses its own teacher. Equal weights combine the same teachers evenly. Trained once, no updates keeps its first student unchanged. FinShield updates the shared student using the teacher weights above.</p>
    </section>
  </>
}
