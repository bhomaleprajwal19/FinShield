import { useEffect, useState } from 'react'
import { api, BANK_COLOR, count, pct, useApi } from '../api'
import { Bar, Loading } from '../parts'

const BANKS = Object.keys(BANK_COLOR)

export default function Audit() {
  const first = useApi('/audit')
  const [latest, setLatest] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const r = latest ?? first.data
  if (!r) return <Loading error={first.error} />
  const send = (path, body, method) => { setBusy(true); return api(path, body, method).then((x) => { setLatest(x); setError(null) }, setError).finally(() => setBusy(false)) }
  return (
    <>
      <h1>Can a bank lie about its frauds?</h1>
      <p className="lead">Trust is earned with confirmed frauds. So a bank could invent some, to get more say. An auditor therefore opens a few of its cases in every round. A bank with an invented case loses all trust.</p>
      <Round key={r.step} r={r} send={send} busy={busy} />
      {error && <p className="problem">{error.message}</p>}
      <Chain r={r} send={send} busy={busy} />
      <Privacy step={r.step} />
    </>
  )
}

function Round({ r, send, busy }) {
  const [v, setV] = useState({ liar: r.liar, lie: r.lie, checks: r.checks })
  const change = (part) => setV({ ...v, ...part })
  const liar = r.liar === null ? null : r.banks[r.liar], caught = r.banks.find((b) => b.caught)
  return (
    <section>
      <h2>1. Try a lie</h2>
      <div className="controls">
        <label>Who lies?<select value={v.liar ?? ''} onChange={(e) => change({ liar: e.target.value === '' ? null : +e.target.value })}>
          <option value="">Nobody</option>{BANKS.map((b, k) => <option key={b} value={k}>{b}</option>)}</select></label>
        <label className="grow">Frauds it claims in each of the newest 3 steps: <b>{v.lie}</b><input type="range" min="0" max="200" step="5" value={v.lie} disabled={v.liar === null} onChange={(e) => change({ lie: +e.target.value })} /></label>
        <label className="grow">Cases the auditor opens per bank: <b>{v.checks}</b><input type="range" min="0" max="15" value={v.checks} onChange={(e) => change({ checks: +e.target.value })} /></label>
        <button className="primary" disabled={busy} onClick={() => send('/audit', { step: r.step, ...v })}>Run the audit</button>
      </div>
      <p aria-live="polite" className={caught ? 'now changed' : 'now'}>{
        !liar || String(liar.claimed) === String(liar.real) ? 'All banks told the truth. Nobody loses trust.'
          : caught ? `${caught.name} is caught. Its trust falls from ${pct(liar.trust_claimed)} to 0%.`
            : r.checks ? `${liar.name} was lucky: every opened case was real. Its lie gives it ${pct(liar.trust_claimed)} trust instead of ${pct(liar.trust_honest)}.`
              : `Nobody checked. The lie gives ${liar.name} ${pct(liar.trust_claimed)} trust instead of ${pct(liar.trust_honest)}.`}</p>
      <div className="scroll"><table className="work">
        <thead><tr><th>Bank</th><th>Frauds it reports for steps {r.steps[0]} to {r.steps.at(-1)}</th><th>Cases the auditor opened</th><th className="num">Trust if honest</th><th className="num">Trust it asks for</th><th>Trust after the audit</th></tr></thead>
        <tbody>{r.banks.map((b) => (
          <tr key={b.name}><td><i className="dot" style={{ background: BANK_COLOR[b.name] }} />{b.name}</td>
            <td className="counts">{b.claimed.map((n, i) => <span key={i} className={n !== b.real[i] ? 'false' : ''} title={`Step ${r.steps[i]}: really ${b.real[i]}`}>{n}</span>)}</td>
            <td>{b.opened.length === 0 ? 'None' : b.opened.map((c, i) => <span key={i} className={c.real ? 'case' : 'case false'} title={`Case ${c.case}, step ${c.step}`}>{c.real ? 'real' : 'invented'}</span>)}</td>
            <td className="num">{pct(b.trust_honest)}</td><td className="num">{pct(b.trust_claimed)}</td>
            <td><div className="barcell"><Bar value={b.trust_audited} color={BANK_COLOR[b.name]} label={pct(b.trust_audited)} /><b>{pct(b.trust_audited)}</b></div></td></tr>))}</tbody>
      </table></div>
      <p className="quiet">We live in step {r.step}. The honest numbers are the real frauds in our data. Red numbers are false.</p>
      <div className="two">
        <div>
          <h3>Why a big lie is caught first</h3>
          <p>Cases that bring more trust are opened more often. The more trust a bank gains from its lie, the more likely the auditor opens an invented case.</p>
          <p className="formula">chance = 1 − (honest share of its trust)<sup>cases opened</sup></p>
          {liar && <p>Here the honest share is {pct(1 - r.curve[1])}. With {r.checks} {r.checks === 1 ? 'case' : 'cases'}, the lie is found with a chance of <b>{r.curve[r.checks] > 0.999 ? 'over 99.9%' : pct(r.curve[r.checks], 1)}</b>.</p>}
        </div>
        {liar && <Curve r={r} />}
      </div>
    </section>
  )
}

function Curve({ r }) {
  const x = (q) => 44 + q * 26, y = (p) => 170 - p * 150
  return (
    <figure><svg viewBox="0 0 460 215" role="img" aria-label={`Chance to catch the lie: ${r.curve.map((p, q) => `${q} cases ${pct(p)}`).join(', ')}`}>
      {[0, 0.5, 1].map((p) => <g key={p}><line x1="44" x2="446" y1={y(p)} y2={y(p)} stroke={p ? '#e3e6e8' : '#1b1f24'} /><text x="36" y={y(p) + 5} textAnchor="end">{pct(p)}</text></g>)}
      <polyline points={r.curve.map((p, q) => `${x(q)},${y(p)}`).join(' ')} fill="none" stroke="#1b1f24" strokeWidth="2" />
      <circle cx={x(r.checks)} cy={y(r.curve[r.checks])} r="6" fill="#a93226" />
      {[0, 5, 10, 15].map((q) => <text key={q} x={x(q)} y="190" textAnchor="middle">{q}</text>)}
      <text x="245" y="210" textAnchor="middle">Cases opened per round</text>
    </svg><figcaption>Chance that this lie is found in one round. The red dot is your choice.</figcaption></figure>
  )
}

function Chain({ r, send, busy }) {
  const reports = r.log.filter((e) => e.what === 'Report')
  return (
    <section>
      <h2>2. A log that nobody can change in secret</h2>
      <p>Before the audit, every bank seals its report with a fingerprint (SHA-256). It cannot swap cases afterwards. Every entry also holds the fingerprint of the entry before it.</p>
      <div className="actions">
        {reports.slice(0, 2).map((e) => <button key={e.number} disabled={busy || r.broken !== null} onClick={() => send(`/audit/change/${e.number}`, null, 'POST')}>Secretly change entry {e.number}</button>)}
        <span aria-live="polite" className={r.broken ? 'now changed' : 'now'}>{r.broken ? `Entry ${r.broken} no longer fits its fingerprint. Step ${r.changed.field} was ${r.changed.old} and is now ${r.changed.new}.` : 'All fingerprints fit.'}</span>
      </div>
      <div className="scroll"><table className="work log">
        <thead><tr><th>Entry</th><th>Written by</th><th>Content</th><th>Entry before</th><th>Own fingerprint</th></tr></thead>
        <tbody>{r.log.map((e) => (
          <tr key={e.number} className={r.broken && e.number >= r.broken ? 'broken' : ''}><td>{e.number}</td><td>{e.who}<br /><span className="quiet">{e.what}</span></td><td>{describe(e)}</td><td><code>{e.before.slice(0, 8)}</code></td><td><code>{e.hash.slice(0, 8)}</code></td></tr>))}</tbody>
      </table></div>
      <p className="quiet">Run the audit again to start a new log. In a real system every bank keeps its own copy, so nobody could replace the whole chain. The log proves that a report was not changed later. Only the auditor can find out if it was true.</p>
    </section>
  )
}

function describe(e) {
  if (e.what === 'Report') return <>{count(e.content.cases)} confirmed frauds. Newest: {Object.entries(e.content.frauds).slice(-3).map(([s, n]) => `${n} in step ${s}`).join(', ')}</>
  if (e.what === 'Trust') return Object.entries(e.content).map(([b, t]) => `${b} ${pct(t)}`).join(', ')
  return `${e.content.opened.length} cases opened, ${e.content.invented} invented`
}

const LEVELS = [10, 1, 0.5, 0.2, 0.1, 0.05]

function Privacy({ step }) {
  const [level, setLevel] = useState(1)
  const [round, setRound] = useState(0)
  const [r, setR] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => { let live = true; api(`/privacy?epsilon=${LEVELS[level]}&step=${step}`).then((x) => live && setR(x), (e) => live && setError(e)); return () => { live = false } }, [level, round, step])
  return (
    <section>
      <h2>3. Can a bank hide its exact fraud numbers?</h2>
      <p>Yes. It adds random noise before it sends them. This is called differential privacy. The smaller ε (epsilon) is, the more is hidden.</p>
      <div className="controls">
        <label className="grow">More hidden to the right: <b>ε = {LEVELS[level]}</b><input type="range" min="0" max={LEVELS.length - 1} value={level} onChange={(e) => setLevel(+e.target.value)} /></label>
        <button onClick={() => setRound(round + 1)}>New random noise</button>
      </div>
      {!r ? <Loading error={error} /> : <div className="scroll"><table className="work">
        <thead><tr><th>Bank</th><th>Real frauds, steps {r.steps[0]} to {r.steps.at(-1)}</th><th>What the server sees</th><th className="num">Trust, real numbers</th><th className="num">Trust, noisy numbers</th></tr></thead>
        <tbody>{r.banks.map((b) => <tr key={b.name}><td><i className="dot" style={{ background: BANK_COLOR[b.name] }} />{b.name}</td>
          {['real', 'sent'].map((k) => <td key={k} className="counts">{b[k].map((n, i) => <span key={i}>{r.steps[i] <= b.known_to ? n : '–'}</span>)}</td>)}
          <td className="num">{pct(b.trust)}</td><td className="num">{pct(b.trust_sent)}</td></tr>)}</tbody>
      </table></div>}
      <p className="quiet">A dash means that the bank has not confirmed the frauds of that step yet. The noise hides whether any single fraud is part of the counts, as long as each count is sent only once. The banks’ answers on shared payments have no such guarantee.</p>
    </section>
  )
}
