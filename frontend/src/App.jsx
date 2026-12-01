import React, { useEffect, useState } from 'react'
import { BookIllustration, Icon, LoopIcon } from './Icons.jsx'
import { api } from './api.js'
import { Session } from './Session.jsx'

export function App() {
  const [language, setLanguage] = useState('en')
  const [split, setSplit] = useState('practice')
  const [view, setView] = useState('reading')
  const [catalog, setCatalog] = useState([])
  const [selected, setSelected] = useState(null)
  const [seen, setSeen] = useState([])
  const [results, setResults] = useState([])
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [opening, setOpening] = useState(false)
  const [healthLoading, setHealthLoading] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [catalogAttempt, setCatalogAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setHealthLoading(true)
    setHealthError('')
    api('/health', { signal: controller.signal, timeoutMs: 5000 }).then(value => { if (!controller.signal.aborted) setHealth(value) }).catch(failure => { if (!controller.signal.aborted) { setHealth(null); setHealthError(failure.message) } }).finally(() => { if (!controller.signal.aborted) setHealthLoading(false) })
    return () => controller.abort()
  }, [attempt])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    setCatalog([])
    api(`/passages?language=${language}&split=${split}`, { signal: controller.signal }).then(value => { if (!controller.signal.aborted) setCatalog(value) }).catch(failure => { if (!controller.signal.aborted) setError(failure.message) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [language, split, catalogAttempt])

  async function openPassage(id) {
    if (opening) return
    setOpening(true)
    setError('')
    try {
      const passage = await api(`/passages/${id}`)
      setSeen(value => [...new Set([...value, id])])
      setSelected(passage)
    } catch (failure) { setError(failure.message) }
    finally { setOpening(false) }
  }

  const languageResults = results.filter(result => result.language === language)
  const visibleCatalog = catalog.filter(passage => split !== 'evaluation' || !seen.includes(passage.id))
  return <div className={`app ${selected ? 'is-focused' : ''}`}>
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar"><a href="/" className="brand" aria-label="ReadLoops home"><LoopIcon /><span>readloops</span></a><nav aria-label="Main navigation">{[['reading', 'book', 'Read'], ['progress', 'check', 'This visit'], ['setup', 'settings', 'Setup']].map(([name, icon, label]) => <button key={name} className={`nav-button ${view === name ? 'is-selected' : ''}`} aria-label={label} aria-current={view === name ? 'page' : undefined} disabled={opening} onClick={() => setView(name)}><Icon name={icon} /><span>{label}</span></button>)}</nav><div className="sidebar-footer"><span className="tiny-book"><Icon name="book" /></span><span>English & Greek<br /><small>Reading practice for adults</small></span></div></aside>
    <div className="workspace"><header className="topbar"><span className="page-label">{selected ? 'Reading session' : view === 'setup' ? 'Local setup' : view === 'progress' ? 'This visit' : 'Reading practice'}</span><span className="age-label">18+</span></header>
      <main id="main" tabIndex={-1}>{selected ? <Session key={selected.id} passage={selected} onFinish={result => setResults(value => [...value, result])} onLeave={() => setSelected(null)} /> : view === 'setup' ? <section className="setup-card"><span className="setup-icon"><Icon name="settings" /></span><h1>Local setup</h1><div className="connection-row"><span>Backend connection</span><strong role="status">{healthLoading ? 'Checking...' : health ? 'Connected' : 'Unavailable'}</strong></div><div className="connection-row"><span>Speech model</span><strong>{health?.speech?.ready ? 'Ready on CPU' : 'Not ready'}</strong></div>{healthError && <p className="error-message" role="alert">{healthError}</p>}{health && !health.speech?.ready && <p className="connection-help">Run <code>.\.venv\Scripts\python.exe backend\download_model.py</code> from the project folder, then check again.</p>}<button className="primary-button" disabled={healthLoading} onClick={() => setAttempt(value => value + 1)}>Check connection</button><div className="setup-note"><h2>On this computer</h2><p>Whisper base / CPU INT8. Audio is processed locally. You can also complete a reading session without recording.</p><p>Sessions are not saved after refresh yet.</p></div></section> : <>
        <div className="page-heading"><div><h1>{view === 'progress' ? 'This visit' : 'Let’s read.'}</h1><p>{view === 'progress' ? 'English and Greek results stay separate.' : 'A short passage. Your own pace.'}</p></div><div className="language-picker" role="group" aria-label="Reading language"><button disabled={opening} aria-pressed={language === 'en'} onClick={() => setLanguage('en')}><span className="language-symbol english" aria-hidden="true">Aa</span>English</button><button lang="el" disabled={opening} aria-pressed={language === 'el'} onClick={() => setLanguage('el')}><span className="language-symbol greek" aria-hidden="true">Ω</span>Ελληνικά</button></div></div>
        {view === 'progress' ? <section className="flow-card"><p className="notice-box">Results last until refresh. Unseen checks use separate passages, but a new visit cannot yet remember what you have read.</p>{['practice', 'evaluation'].map(group => <div key={group}><h2>{group === 'practice' ? 'Practice' : 'Unseen checks'}</h2>{!languageResults.some(result => result.split === group) && <p className="muted">No completed sessions yet.</p>}<ul className="result-list">{languageResults.filter(result => result.split === group).map(result => <li key={result.id}><strong lang={language}>{result.title}</strong><span>Exercise: {result.exerciseCorrect ? 'correct' : 'reviewed'} / {result.compared ? `${result.kept} word suggestions kept` : 'no word comparison'} / {result.seconds}s</span><small>{result.mode === 'manual' ? 'Typed or self-reviewed' : result.mode === 'speech-edited' ? 'Edited local transcript' : 'Local transcript'}{result.compared ? ` / text difference rate: ${(result.wordDifferenceRate * 100).toFixed(1)}%` : ''}</small></li>)}</ul></div>)}<p className="small-note">The text difference rate compares passage words with transcript words before dismissed suggestions. It can exceed 100% with many extra words. It is not a reading ability or pronunciation score. The passage sets are not calibrated for difficulty.</p></section> : <>
          <div className="mode-picker" role="group" aria-label="Passage set"><button disabled={opening} aria-pressed={split === 'practice'} onClick={() => setSplit('practice')}>Practice</button><button disabled={opening} aria-pressed={split === 'evaluation'} onClick={() => setSplit('evaluation')}>Unseen check</button></div>
          {split === 'evaluation' && <p className="notice-box">These passages are separate from practice. Opening one removes it from this visit’s unseen list, even if you leave early. Refreshing resets this list.</p>}
          {error && <div className="error-message" role="alert"><p>{error}</p><button className="secondary-button" onClick={() => setCatalogAttempt(value => value + 1)}>Retry loading passages</button></div>}
          <div className="reading-layout"><section className="passage-list" aria-label="Choose a passage">{loading ? <p role="status">Loading passages...</p> : visibleCatalog.map(passage => <article className="passage-choice" key={passage.id}><span className="mini-book"><Icon name="book" /></span><div><h2 lang={language}>{passage.title}</h2><p>{passage.word_count} words / {language === 'en' ? 'English' : 'Greek'}</p></div><button className="secondary-button" disabled={opening} onClick={() => openPassage(passage.id)}>Read</button></article>)}{!loading && !error && !visibleCatalog.length && <p className="notice-box">You have opened every unseen passage in this language during this visit. Return to practice to read again.</p>}{opening && <p role="status">Opening passage...</p>}</section><aside className="reading-aside"><section className="start-card"><div className="illustration-area"><BookIllustration /></div><div className="start-content"><h2>Read. Review. Practise.</h2><p>Choose a passage to begin.<br />Recording is optional.</p></div></section><section className="reading-tip"><span className="tip-icon"><Icon name="sound" /></span><div><h3>Your words, your say</h3><p>Correct the transcript and dismiss any suggestion that does not fit your reading.</p></div></section></aside></div>
        </>}
      </>}</main><footer className="page-footer"><span>readloops</span><span>English & Greek</span></footer></div>
  </div>
}
