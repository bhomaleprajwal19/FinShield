import { useEffect, useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { BANK_COLOR, pct, useApi } from '../api'
import { Bar, Loading } from '../parts'

const LINES = [
  ['finshield', 'FinShield', '#1b1f24', undefined, 3],
  ['equal', 'Same method, equal trust', '#6a4ce2', '2 4', 2],
  ['never_retrained', 'Trained once, never updated', '#8a939b', '7 5', 2],
]
const FIRST = 35, LAST = 49

/** How good the warning is in this setup, over all data splits. */
function alarmText(splits) {
  const right = splits.filter((s) => s.after).length, wrong = splits.reduce((n, s) => n + s.before, 0)
  return `The warning needs at least 5 confirmed frauds. In this setup it noticed the change in ${right} of ${splits.length} data splits and gave ${wrong} false ${wrong === 1 ? 'warning' : 'warnings'} before it.`
}

export default function Simulation() {
  const { data, error } = useApi('/results')
  const [setup, setSetup] = useState(null)
  const [step, setStep] = useState(FIRST)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => (step < LAST ? setStep(step + 1) : setPlaying(false)), step === data?.shift_step ? 2600 : 1100)
    return () => clearTimeout(timer)
  }, [playing, step, data])
  if (!data) return <Loading error={error} />

  const key = setup ?? data.main_setup
  const delays = key.split('-').map(Number)
  const runs = data.steps[key]
  const now = data.trust[key].find((h) => h.step === step)
  const at = (m, s) => runs[m].find((r) => r.step === s)
  const share = (r) => (r.frauds ? r.caught / Math.min(r.frauds, r.reviewed) : null)
  const rows = runs.finshield.map((r) => ({
    step: r.step, ...Object.fromEntries(LINES.map(([m]) => [m, r.step <= step ? share(at(m, r.step)) : null])),
  }))
  const caught = (m, from) => runs[m].filter((r) => r.step >= from && r.step <= step).reduce((n, r) => n + r.caught, 0)
  const total = (from) => runs.finshield.filter((r) => r.step >= from && r.step <= step).reduce((n, r) => n + r.frauds, 0)
  const after = step >= data.shift_step
  const play = () => { if (step === LAST) setStep(FIRST); setPlaying(!playing) }

  return (
    <>
      <h1>What happens when fraud changes</h1>
      <p className="lead">Press Play to move through 15 time steps the models had never seen. In step {data.shift_step} a large criminal market closed, and fraud suddenly looked different.</p>
      <div className="controls">
        <button className="primary" onClick={play}>{playing ? 'Pause' : step === LAST ? 'Play again' : 'Play'}</button>
        <label className="grow">Time step {step}
          <input type="range" min={FIRST} max={LAST} value={step} onChange={(e) => { setPlaying(false); setStep(+e.target.value) }} />
        </label>
        <label>Who confirms fraud first?
          <select value={key} onChange={(e) => setSetup(e.target.value)}>{Object.entries(data.setups).map(([k, name]) => <option key={k} value={k}>{name}</option>)}</select>
        </label>
      </div>
      <p className={'now' + (after ? ' changed' : '')} aria-live="polite">
        {step < data.shift_step ? 'Fraud still looks like the past.' : step === data.shift_step ? 'Fraud has just changed. No bank has confirmed the new kind yet.' : 'Banks are confirming the new kind of fraud, one after another.'}
      </p>
      <div className="sim">
        <section>
          <h2>Whom the server trusts</h2>
          {data.banks.map((b, k) => (
            <div className="trust" key={b}>
              <div className="row"><span>{b}</span><b>{pct(now.trust[k])}</b></div>
              <Bar value={now.trust[k]} color={BANK_COLOR[b]} label={`${b} trust ${pct(now.trust[k])}`} />
              <span className="quiet">Knows its frauds up to step {now.confirmed_to[k]} ({delays[k]} {delays[k] === 1 ? 'step' : 'steps'} behind)</span>
            </div>
          ))}
        </section>
        <section>
          <h2>Frauds caught, out of those analysts could catch</h2>
          <div className="legend">{LINES.map(([m, name, color, dash, w]) => <span key={m}><svg width="30" height="8" aria-hidden="true"><line x1="0" x2="30" y1="4" y2="4" stroke={color} strokeWidth={w} strokeDasharray={dash} /></svg>{name}</span>)}</div>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={rows} margin={{ top: 22, right: 12, left: -8, bottom: 4 }}>
              <CartesianGrid vertical={false} stroke="#e3e6e8" />
              <XAxis dataKey="step" type="number" domain={[FIRST, LAST]} ticks={[35, 37, 39, 41, 43, 45, 47, 49]} tickLine={false} stroke="#5b646d" />
              <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickFormatter={(v) => pct(v)} axisLine={false} tickLine={false} stroke="#5b646d" />
              <Tooltip labelFormatter={(s) => `Step ${s}`} formatter={(v, name, p) => { const r = at(p.dataKey, p.payload.step); return [`${r.caught} caught, ${r.frauds} frauds in total`, name] }} />
              <ReferenceLine x={data.shift_step} stroke="#c0392b" label={{ value: 'fraud changes', position: 'top', fill: '#a93226', fontSize: 14 }} />
              {[...LINES].reverse().map(([m, name, color, dash, w]) => <Line key={m} dataKey={m} name={name} stroke={color} strokeWidth={w} strokeDasharray={dash} dot={m === 'finshield' ? { r: 3, fill: color } : false} isAnimationActive={false} connectNulls />)}
            </LineChart>
          </ResponsiveContainer>
        </section>
      </div>
      <section className="watch">
        <h2>Fraud change warning</h2>
        <p>Each time a bank confirms old cases, it looks back: how many of those frauds had its own teacher given a risk of 50% or more? If that is fewer than half, fraud has probably changed.</p>
        <table>
          <thead><tr><th>Bank</th><th>Just confirmed</th><th>Its teacher had noticed</th><th>Warning</th></tr></thead>
          <tbody>{data.watch[key].find((w) => w.step === step).banks.map((w, k) => (
            <tr key={k}><td>{data.banks[k]}</td><td>{w.of_step < FIRST ? `Step ${w.of_step}, before the test began` : `${w.frauds} ${w.frauds === 1 ? 'fraud' : 'frauds'} of step ${w.of_step}`}</td><td>{w.frauds ? `${w.seen} of ${w.frauds}` : '–'}</td><td className={w.warning ? 'hold' : ''}>{w.warning ? 'Fraud has changed' : 'None'}</td></tr>))}</tbody>
        </table>
        <p className="quiet">{alarmText(data.alarms[key])} The usual drift score compares how the data looks. In this step it is {data.data_shift.find((d) => d.step === step).psi.toFixed(2)}, and its alarm limit is 0.25.</p>
      </section>
      <h2>Frauds caught so far</h2>
      <table>
        <thead><tr><th>Method</th><th className="num">Since step {FIRST}</th><th className="num">Since fraud changed</th></tr></thead>
        <tbody>
          {[LINES[0], ['alone', 'Each bank alone'], ...LINES.slice(1)].map(([m, name]) => <tr key={m} className={m === 'finshield' ? 'ours' : ''}><td>{name}</td><td className="num">{caught(m, FIRST)}</td><td className="num">{after ? caught(m, data.shift_step) : '–'}</td></tr>)}
          <tr className="quiet"><td>All frauds in the test data</td><td className="num">{total(FIRST)}</td><td className="num">{after ? total(data.shift_step) : '–'}</td></tr>
        </tbody>
      </table>
      <p className="quiet">Analysts review the riskiest {pct(data.review_share)} of payments in each step, for every method. This page replays saved results of one of our {data.splits} data splits. Steps 45 and 46 have very few frauds, so their points jump around.</p>
    </>
  )
}
