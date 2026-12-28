import { useApi } from '../api'
import { Loading } from '../parts'

export default function Testing() {
  const { data, error } = useApi('/tests')
  if (!data) return <Loading error={error} />
  const passed = data.cases.filter((c) => c.result === 'passed').length
  return (
    <>
      <h1>Test cases</h1>
      <p className="lead">{passed} of {data.cases.length} tests passed in the last complete run, on {new Date(data.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}.</p>
      <p>Tests TC01 to TC05 check the formulas. The others use the running service, as a bank would. Run them again with <code>venv/bin/python -m pytest tests</code>.</p>
      <div className="scroll"><table className="work">
        <thead><tr><th>No.</th><th>Test</th><th>Input</th><th>Expected result</th><th className="num">Time</th><th>Result</th></tr></thead>
        <tbody>{data.cases.map((c) => <tr key={c.id}><td>{c.id}</td><td>{c.name}</td><td>{c.input}</td><td>{c.expected}</td><td className="num">{c.seconds.toFixed(1)} s</td><td className={c.result === 'failed' ? 'hold' : 'check'}>{c.result[0].toUpperCase() + c.result.slice(1)}</td></tr>)}</tbody>
      </table></div>
    </>
  )
}
