import { useState } from 'react'

const DIAGRAMS = [
  ['architecture', 'Architecture', 'Who does what. Customer data and labels never leave the grey box on the left.', 1000],
  ['data_flow', 'Data flow', 'Level 1 data flow diagram: six processes and five data stores.', 700],
  ['use_case', 'Use cases', 'What bank staff, fraud analysts and the auditor can do.', 820],
  ['activity', 'Activity', 'What happens to one payment, from arrival to decision.', 560],
  ['sequence', 'Sequence', 'One training round, then one payment.', 1000],
  ['class', 'Classes', 'The main classes and modules of the code.', 760],
  ['database', 'Data model', 'Only alerts are kept in the SQLite database. Transactions and student models are files.', 1080],
]

const MODULES = [
  ['Data split', 'ml/data.py', 'Cuts the transaction graph into three banks and one shared, unlabelled set'],
  ['Teachers', 'ml/teachers.py, models.py, trees.py', 'Each bank trains XGBoost and GraphSAGE + Transformer on its own data at every step'],
  ['Trust and distillation', 'ml/trust.py', 'The four novelties: trust, weights per payment, importance of lessons, audit'],
  ['Replay and evaluation', 'ml/simulate.py, evaluate.py', 'Runs steps 35 to 49 in order and compares all methods on five data splits'],
  ['Second dataset', 'ml/second_dataset.py', 'The same method on 284,807 card payments'],
  ['Live training', 'backend/workflow.py', 'The bank rooms and the central server on the page Train together'],
  ['Audit', 'backend/audit.py', 'Opens reported cases, keeps the tamper-proof log and adds privacy noise'],
  ['Scoring', 'backend/scoring.py', 'Risk, five main reasons and linked payments for one transaction'],
  ['Alerts', 'backend/database.py', 'Stores alerts and analyst decisions in SQLite'],
  ['Service', 'backend/app.py', 'The API that a bank calls'],
  ['Website', 'frontend/src/pages', 'One file per page'],
]

const API = [
  ['POST /api/score', 'A bank sends one payment and gets risk, decision and reasons'],
  ['POST /api/check-file', 'Scores a CSV file with many payments'],
  ['GET /api/payments', 'All payments of one bank in one step, riskiest first'],
  ['POST /api/workflow/banks/{bank}/train', 'Trains the teacher of one bank'],
  ['POST /api/workflow/server', 'Blends the answers and trains the student'],
  ['POST /api/audit', 'Runs one audit of the reported frauds'],
  ['POST /api/alerts/{id}/verdict', 'Saves the decision of an analyst'],
]

export default function System() {
  const [open, setOpen] = useState(0)
  const [file, name, text, width] = DIAGRAMS[open]
  return (
    <>
      <h1>How the system is built</h1>
      <section>
        <div className="choices" role="group" aria-label="Diagram">{DIAGRAMS.map(([f, n], i) => <button key={f} aria-pressed={i === open} onClick={() => setOpen(i)}>{n}</button>)}</div>
        <p>{text}</p>
        <div className="scroll"><img className="diagram" src={`/diagrams/${file}.svg`} alt={`${name} diagram. ${text}`} style={{ maxWidth: width, minWidth: Math.min(width, 640) }} /></div>
      </section>
      <section>
        <h2>Modules</h2>
        <div className="scroll"><table className="work"><thead><tr><th>Module</th><th>Code</th><th>What it does</th></tr></thead>
          <tbody>{MODULES.map(([m, c, d]) => <tr key={m}><td>{m}</td><td><code>{c}</code></td><td>{d}</td></tr>)}</tbody></table></div>
      </section>
      <section>
        <h2>How a bank connects</h2>
        <p>A bank calls the FinShield service before it approves a payment. These are the main calls. The <a href="/docs">full API page</a> lets you try them.</p>
        <div className="scroll"><table className="work"><thead><tr><th>Call</th><th>What it does</th></tr></thead>
          <tbody>{API.map(([c, d]) => <tr key={c}><td><code>{c}</code></td><td>{d}</td></tr>)}</tbody></table></div>
      </section>
    </>
  )
}
