import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, BANK_COLOR, pct, useApi } from '../api'
import { Bar, Loading } from '../parts'

const BANKS = Object.keys(BANK_COLOR)
const n2 = (v) => v.toFixed(2)
const signed = (v) => (v < 0 ? '−' : '+') + Math.abs(v).toFixed(3)

const PAPERS = [
  ['Tang and Liu, 2024 (our base paper)', 'https://doi.org/10.1109/ACCESS.2024.3387841', 'Several teachers train one small fraud model', 'Teachers count by fixed loss weights'],
  ['Lin et al., 2020 (FedDF)', 'https://arxiv.org/abs/2006.07242', 'A server blends the sites’ models by their predictions on unlabelled data', 'Every site counts the same'],
  ['Cho et al., 2022 (Fed-ET)', 'https://arxiv.org/abs/2204.12703', 'Confident sites count more for each sample', 'Does not look at time'],
  ['Kovalchuk et al., 2025', 'https://arxiv.org/abs/2509.15147', 'Asks “who to trust?” for each sample', 'Does not look at time or late labels'],
  ['Dal Pozzolo et al., 2018', 'https://boracchi.faculty.polimi.it/docs/2017_FraudsTNNLS.pdf', 'Fraud changes, and labels arrive late', 'One stream of card data, no banks that help each other'],
  ['Weber et al., 2019', 'https://arxiv.org/abs/1908.02591', 'The Bitcoin data we use, and the sudden change in step 43', 'All tested models fail after the change'],
]

export default function Research() {
  const { data, error } = useApi('/results')
  if (!data) return <Loading error={error} />
  const main = data.scores[data.main_setup], gains = data.gains[data.main_setup]
  return (
    <>
      <h1>Our research: whom should a bank trust when fraud changes?</h1>
      <p className="lead">Banks do not confirm fraud at the same speed. When criminals change their method, the first bank to confirm the new cases knows something the others do not. We test whether trusting that bank more helps everyone.</p>

      <section>
        <h2>What others have done, and what is missing</h2>
        <div className="scroll"><table className="work">
          <thead><tr><th>Paper</th><th>Its idea</th><th>What it leaves open</th></tr></thead>
          <tbody>{PAPERS.map(([name, url, idea, gap]) => <tr key={name}><td><a href={url}>{name}</a></td><td>{idea}</td><td>{gap}</td></tr>)}</tbody>
        </table></div>
        <p><b>The gap:</b> papers about whom to trust ignore time, and papers about late fraud labels look at one institution. In our search we found no paper that lets a bank's trust depend on how recently it confirmed fraud.</p>
      </section>

      <section>
        <h2>Our novelties</h2>
        <p>Move the sliders. The numbers come from the same code that runs the real system. The fourth novelty, audited trust, has <Link to="/audit">its own page</Link>.</p>
        <Playground />
      </section>

      <section>
        <h2>What we found</h2>
        <ol className="findings">
          <li><b>Trusting recent experience works.</b> It raised PR-AUC from {main.equal.pr_auc.toFixed(3)} to {main.temporal.pr_auc.toFixed(3)} and found {Math.round(main.temporal.caught_after)} instead of {Math.round(main.equal.caught_after)} of {Math.round(main.equal.frauds_after)} frauds after the change.</li>
          <li><b>The usual drift alarm stays silent.</b> It compares how the data looks. When fraud changed, its score was only {data.data_shift.find((d) => d.step === data.shift_step).psi.toFixed(2)}, far below the usual limit of 0.25. Our <Link to="/simulation">fraud change warning</Link> looks at confirmed frauds instead, and it raised a warning in {data.alarms[data.main_setup].filter((s) => s.after).length} of {data.splits} splits.</li>
        </ol>
      </section>

      <section>
        <h2>Against a published method</h2>
        <p>Fed-ET (Cho et al., 2022) lets the most confident bank count more for each payment, but it does not look at time. We put its weighting rule into our system, with the same teachers, the same kind of student, the same payments, and equal trust in every bank.</p>
        <Versus rows={[['Every bank counts the same', main.equal], ['Weighting rule of Fed-ET', main.fed_et], ['FinShield', main.finshield]]} />
        <p>FinShield scored higher than the Fed-ET rule in {gains.published.gains.filter((v) => v > 0).length} of {data.splits} data splits, on average by {signed(gains.published.mean)}. This is when {data.setups[data.main_setup]}.</p>
      </section>

      <section>
        <h2>What if a bank lies?</h2>
        <p>Trust depends on fraud counts, so a bank could invent frauds. We let Cobalt Trust do that in each of the newest three steps. In the test with an audit, an auditor opens 5 cases per bank and round. A bank with an invented case loses its trust for good.</p>
        <Versus rows={[['All banks are honest', main.finshield], ['Every bank counts the same', main.equal], ['Cobalt claims 200 frauds per step', main.liar], ['The same lie, with our audit', main.liar_audited], ['Cobalt claims 10 frauds per step', main.small_liar], ['The same lie, with our audit', main.small_audited]]} />
        <p>Without an audit, the big lie pushes the result below equal trust. With the audit, the lying bank was caught in the first round in all {data.caught_in.liar_audited.length} splits, and the damage was gone. <Link to="/audit">Try it yourself</Link>.</p>
        <p className="quiet">Known before us: spot checks, sealed reports, and <a href="https://arxiv.org/abs/2504.12577">a check of false data sizes in federated learning</a> (Wu et al., 2025). New here: the checks follow the trust that each case brings, so the biggest gain from lying is checked most. We found no paper that does this for fraud counts, but our search was short.</p>
      </section>

      <section>
        <h2>How much can the banks hide?</h2>
        <Versus rows={[['Exact answers and counts', main.finshield], ['Fraud counts with noise, ε = 1', main.counts_eps_1], ['Fraud counts with strong noise, ε = 0.1', main.counts_eps_01], ['Answers rounded to 0%, 10%, 20% …', main.answers_tenths], ['Answers only “fraud” or “normal”', main.answers_yes_no]]} />
        <p>Quite a lot. Noise on the fraud counts costs almost nothing, because trust depends on large differences between banks. Rounded answers cost {Math.abs(gains.answers_tenths.mean).toFixed(3)}, and plain yes-or-no answers cost {Math.abs(gains.answers_yes_no.mean).toFixed(3)}.</p>
        <p className="quiet">The noise gives the counts a formal guarantee (differential privacy). Rounding reveals less, but it is not a formal guarantee.</p>
      </section>

      <section>
        <h2>Did we just pick lucky settings?</h2>
        <p>A confirmed fraud loses half its value after 2 steps. We chose this number, so we also tested others.</p>
        <Versus rows={[['Half after 1 step', main.half_life_1], ['Half after 2 steps (our choice)', main.finshield], ['Half after 4 steps', main.half_life_4], ['Half after 8 steps', main.half_life_8], ['Every bank counts the same', main.equal]]} />
        <p>Every setting beats equal trust. The faster old frauds lose value, the better the result, which supports our idea that fresh experience matters.</p>
      </section>


    </>
  )
}

function Versus({ rows }) {
  return (
    <div className="scroll"><table className="work versus">
      <thead><tr><th>Version</th><th>PR-AUC, all test steps</th><th className="num">Frauds found after the change</th></tr></thead>
      <tbody>{rows.map(([name, s]) => <tr key={name} className={name === 'FinShield' ? 'ours' : ''}><td>{name}</td><td><div className="barcell"><Bar value={s.pr_auc} color={name === 'FinShield' ? '#1b1f24' : '#a7afb6'} label={s.pr_auc.toFixed(3)} /><b>{s.pr_auc.toFixed(3)}</b></div></td><td className="num">{Math.round(s.caught_after)} of {Math.round(s.frauds_after)}</td></tr>)}</tbody>
    </table></div>
  )
}

function Slider({ label, value, set, min = 0, max = 100, show = value }) {
  return <label className="slide"><span>{label}</span><b>{show}</b><input type="range" min={min} max={max} value={value} onChange={(e) => set(+e.target.value)} /></label>
}

function Playground() {
  const [v, setV] = useState({ frauds: [20, 20, 20], delays: [1, 4, 8], answers: [85, 40, 10], age: 0 })
  const [r, setR] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    let live = true
    const timer = setTimeout(() => api('/try', { ...v, answers: v.answers.map((a) => a / 100) }).then((x) => live && (setR(x), setError(null)), (e) => live && setError(e)), 60)
    return () => { live = false; clearTimeout(timer) }
  }, [v])
  if (!r) return <Loading error={error} />
  const change = (key, k) => (n) => setV({ ...v, [key]: v[key].map((o, i) => (i === k ? n : o)) })
  return (
    <div className="play">
      {error && <p className="problem">{error.message}</p>}
      <article>
        <h3>Trust the bank with recent experience</h3>
        <p className="quiet">Novelty 3 on the slides: temporal-aware teacher selection</p>
        <div className="try">
          <div>{BANKS.map((b, k) => (
            <fieldset key={b} style={{ '--mark': BANK_COLOR[b] }}><legend>{b}</legend>
              <Slider label="Steps to confirm a fraud" value={v.delays[k]} set={change('delays', k)} min={1} max={12} />
              <Slider label="Frauds per step" value={v.frauds[k]} set={change('frauds', k)} />
            </fieldset>))}</div>
          <div className="out">
            <p className="formula">trust = recent frauds, where each counts ½<sup>age ÷ 2</sup></p>
            {BANKS.map((b, k) => <div className="trust" key={b}><div className="row"><span>{b}</span><b>{pct(r.trust[k])}</b></div><Bar value={r.trust[k]} color={BANK_COLOR[b]} /></div>)}
            <p><b>Try this:</b> give Cobalt 1 step and Aurora 8 steps. The trust moves to Cobalt.</p>
          </div>
        </div>
      </article>
      <article>
        <h3>Weigh every payment separately</h3>
        <p className="quiet">Novelty 1 on the slides: transaction-level adaptive teacher weighting</p>
        <div className="try">
          <div>{BANKS.map((b, k) => <Slider key={b} label={`${b} says`} value={v.answers[k]} set={change('answers', k)} show={`${v.answers[k]}% fraud`} />)}</div>
          <div className="out">
            <p className="formula">weight = trust × e<sup>confidence</sup></p>
            <table><thead><tr><th>Bank</th><th className="num">Confidence</th><th className="num">Trust</th><th className="num">Weight</th></tr></thead>
              <tbody>{BANKS.map((b, k) => <tr key={b}><td>{b}</td><td className="num">{n2(r.confidence[k])}</td><td className="num">{pct(r.trust[k])}</td><td className="num"><b>{pct(r.weights[k])}</b></td></tr>)}</tbody></table>
            <p>Server's answer: <b>{pct(r.blend)}</b>. A plain average would say {pct(r.equal)}.</p>
            <p><b>Try this:</b> set Aurora to 50%. It is guessing now, so its weight falls.</p>
          </div>
        </div>
      </article>
      <article>
        <h3>Teach the student the hard cases</h3>
        <p className="quiet">Novelty 2 on the slides: fraud-aware knowledge distillation</p>
        <div className="try">
          <div><Slider label="Age of this payment" value={v.age} set={(age) => setV({ ...v, age })} max={16} show={`${v.age} steps`} /><p className="quiet">The three answers come from the sliders above.</p></div>
          <div className="out">
            <p className="formula">(1 + 4 × answer) × (1 + 8 × disagreement) × ½<sup>age ÷ 4</sup></p>
            <p>{n2(r.fraud_factor)} × {n2(r.dispute_factor)} × {n2(r.recent_factor)} = <b>{r.times.toFixed(1)}</b></p>
            <p>The student studies this payment {r.times.toFixed(1)} times as hard as a calm, normal one of today.</p>
            <p><b>Try this:</b> give all three banks the same answer. Without disagreement, the number drops.</p>
          </div>
        </div>
      </article>
    </div>
  )
}
