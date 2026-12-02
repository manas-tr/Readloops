import React, { useEffect, useState } from 'react'
import { api } from './api.js'

const display = value => value == null ? 'Not available' : Number(value).toFixed(3)
export function Lab({ language }) {
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setReport(null); setError('')
    api(`/lab/report?language=${language}`, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setReport(data) })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [language, refresh])
  async function download() {
    try {
      const rows = await api(`/lab/records?language=${language}`)
      const url = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' }))
      const link = document.createElement('a')
      link.href = url; link.download = `readloops-policy-${language}.json`; link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) { setError(failure.message) }
  }
  return <section className="flow-card">
    <div className="button-row"><button className="secondary-button" onClick={() => setRefresh(value => value + 1)}>Refresh experiments</button><button className="text-button" onClick={download}>Export policy records</button></div>
    {error && <p className="error-message" role="alert">{error}</p>}
    {!report && !error && <p role="status">Loading experiments...</p>}
    {report && <>
      <h2>Delayed reading outcomes</h2><p>{report.reward}</p>
      <dl className="summary-grid"><div><dt>Decisions</dt><dd>{report.ope.assigned}</dd></div><div><dt>Observed rewards</dt><dd>{report.ope.observed}</dd></div><div><dt>Missing rewards</dt><dd>{report.ope.missing_rewards}</dd></div></dl>
      <h2>Offline policy check</h2><p>Predeclared uniform target over six exercise and support choices. These estimates concern the logged contexts.</p>
      <div className="report-table"><table><thead><tr><th>IPS</th><th>SNIPS</th><th>Doubly robust</th><th>Effective sample size</th></tr></thead><tbody><tr><td>{display(report.ope.ips)}</td><td>{display(report.ope.snips)}</td><td>{display(report.ope.doubly_robust)}</td><td>{display(report.ope.ess)}</td></tr></tbody></table></div>
      <p className="notice-box">{report.ope.status}. {report.ope.interval_notice} {report.ope.notice}</p>
      <h2>Local inference</h2><p>Worker: {report.jobs.worker_alive ? 'available' : 'not connected'}. Queued: {report.jobs.states.queued}. Running: {report.jobs.states.running}. Failed: {report.jobs.states.failed}.</p>
      <p>Completed in this language: {report.inference.completed}. End-to-end median: {display(report.inference.p50_end_to_end_seconds)} seconds. p95: {display(report.inference.p95_end_to_end_seconds)} seconds.</p>
      <h2>Confidence validation</h2>{Object.keys(report.calibration).length ? <ul>{Object.entries(report.calibration).map(([key, value]) => <li key={key}>{key}: {value.enabled ? 'enabled' : 'abstaining'}. {value.reason}</li>)}</ul> : <p>No validated calibration artifact. Review and correction remain available.</p>}
      <p className="small-note">{report.notice}</p>
    </>}
  </section>
}
