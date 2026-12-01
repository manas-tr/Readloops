import React, { useEffect, useRef, useState } from 'react'
import { BookIllustration, Icon, LoopIcon } from './Icons.jsx'
import { passages } from './passages.js'

export function App() {
  const [language, setLanguage] = useState('en')
  const [size, setSize] = useState(1)
  const [view, setView] = useState('reading')
  const [focused, setFocused] = useState(false)
  const [connection, setConnection] = useState('checking')
  const [attempt, setAttempt] = useState(0)
  const readingTitle = useRef(null)
  const beginButton = useRef(null)
  const passage = passages[language]
  const wordCount = passage.paragraphs.join(' ').split(/\s+/).length

  // Abort old requests and stop waiting after five seconds.
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    const timeout = window.setTimeout(() => controller.abort(), 5000)
    setConnection('checking')

    async function checkHealth() {
      try {
        const response = await fetch('/api/health', { signal: controller.signal })
        if (!response.ok) throw new Error('Backend unavailable')
        const data = await response.json()
        if (!data || data.status !== 'ok') throw new Error('Unexpected response')
        if (active) setConnection('online')
      } catch {
        if (active) setConnection('offline')
      } finally {
        window.clearTimeout(timeout)
      }
    }

    checkHealth()
    return () => {
      active = false
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [attempt])

  // Enter the passage with the keyboard; Escape restores the opening button.
  useEffect(() => {
    if (!focused) return
    readingTitle.current?.focus()
    function onKeyDown(event) {
      if (event.key === 'Escape') closeReading()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [focused])

  function closeReading() {
    setFocused(false)
    window.requestAnimationFrame(() => beginButton.current?.focus())
  }

  return <div className={`app ${focused ? 'is-focused' : ''}`}>
    <a className="skip-link" href="#main">Skip to content</a>
    <aside className="sidebar">
      <a href="/" className="brand" aria-label="ReadLoops home"><LoopIcon /><span>readloops</span></a>
      <nav aria-label="Main navigation">
        <button className={`nav-button ${view === 'reading' ? 'is-selected' : ''}`} aria-label="Read" aria-current={view === 'reading' ? 'page' : undefined} onClick={() => setView('reading')}><Icon name="book" /><span>Read</span></button>
        <button className={`nav-button ${view === 'setup' ? 'is-selected' : ''}`} aria-label="Setup" aria-current={view === 'setup' ? 'page' : undefined} onClick={() => setView('setup')}><Icon name="settings" /><span>Setup</span></button>
      </nav>
      <div className="sidebar-footer"><span className="tiny-book"><Icon name="book" /></span><span>English & Greek<br /><small>Reading practice for adults</small></span></div>
    </aside>

    <div className="workspace">
      <header className="topbar">
        <span className="page-label">{focused ? 'Reading view' : view === 'reading' ? 'Reading practice' : 'Local setup'}</span>
        {focused ? <button className="secondary-button" onClick={closeReading}><Icon name="close" />Close reading view</button> : <span className="age-label">18+</span>}
      </header>

      <main id="main" tabIndex={-1}>
        {view === 'setup' ? <section className="setup-card" aria-labelledby="setup-title">
          <span className="setup-icon"><Icon name="settings" /></span>
          <h1 id="setup-title">Local setup</h1>
          <p className="muted">Check the connection to your Python backend.</p>
          <div className="connection-row"><span>Backend connection</span><strong className={`connection-status ${connection}`} role="status">{connection === 'checking' ? 'Checking...' : connection === 'online' ? 'Connected' : 'Unavailable'}</strong></div>
          {connection === 'offline' && <p className="connection-help">Start the backend in another terminal, then try again. You can still read the sample passages.</p>}
          <button className="primary-button" disabled={connection === 'checking'} onClick={() => setAttempt(value => value + 1)}>Check connection</button>
          <div className="setup-note"><h2>What works so far</h2><p>Choose a language, change the text size, and open a reading view. Recording, exercises, and saved progress come in later steps.</p></div>
        </section> : <>
          {!focused && <div className="page-heading"><div><h1>Let’s read.</h1><p>A short passage. Your own pace.</p></div><div className="language-picker" role="group" aria-label="Reading language">
            <button aria-pressed={language === 'en'} onClick={() => setLanguage('en')}><span className="language-symbol english" aria-hidden="true">Aa</span>English</button>
            <button lang="el" aria-pressed={language === 'el'} onClick={() => setLanguage('el')}><span className="language-symbol greek" aria-hidden="true">Ω</span>Ελληνικά</button>
          </div></div>}

          <div className="reading-layout">
            <section className="reading-card" aria-labelledby="passage-title">
              <div className="card-toolbar"><span className="passage-label"><span className="mini-book"><Icon name="book" /></span>{language === 'en' ? 'English' : 'Greek'}<span className="toolbar-separator">/</span>Short read</span><div className="size-picker" role="group" aria-label="Text size">
                <button aria-label="Smaller text" disabled={size === 0} onClick={() => setSize(value => Math.max(0, value - 1))}>A<span>−</span></button>
                <button aria-label="Larger text" disabled={size === 2} onClick={() => setSize(value => Math.min(2, value + 1))}>A<span>+</span></button>
              </div></div>
              <article lang={language} className={`passage text-size-${size}`}>
                <div className="passage-meta"><span>{passage.category}</span><span>{wordCount} {language === 'en' ? 'words' : 'λέξεις'}</span></div>
                <h2 id="passage-title" ref={readingTitle} tabIndex={-1}>{passage.title}</h2>
                <div className="page-rule" />
                {passage.paragraphs.map(paragraph => <p key={paragraph}>{paragraph}</p>)}
              </article>
              <div className="passage-footer"><span className="sample-label">Sample passage</span><span>Read it as often as you like.</span></div>
            </section>

            {!focused && <aside className="reading-aside" aria-label="Reading guidance">
              <section className="start-card"><div className="illustration-area"><BookIllustration /></div><div className="start-content"><h2>Ready when you are.</h2><p>Open the page on its own.<br />Read quietly or aloud.</p><button className="primary-button" ref={beginButton} onClick={() => setFocused(true)}><Icon name="focus" />Open reading view</button><span className="microphone-note">No microphone needed</span></div></section>
              <section className="reading-tip"><span className="tip-icon"><Icon name="sound" /></span><div><h3>Try it aloud</h3><p>Pause at a full stop. Take a breath. Then keep going.</p></div></section>
              <p className="feature-note">Recording and feedback will be added later.</p>
            </aside>}
          </div>
        </>}
      </main>
      <footer className="page-footer"><span>readloops</span><span>English & Greek</span></footer>
    </div>
  </div>
}
