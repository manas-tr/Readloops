import React, { useEffect, useRef, useState } from 'react'
import { Icon } from './Icons.jsx'
import { api, postJson } from './api.js'
import { useRecorder } from './useRecorder.js'

const STEPS = ['Read', 'Review', 'Exercise', 'Finish']
const differenceLabels = { skipped: 'Possibly skipped', changed: 'Possibly changed', added: 'Possible extra word' }

export function Session({ passage, onFinish, onLeave }) {
  const [step, setStep] = useState(0)
  const [size, setSize] = useState(1)
  const [text, setText] = useState('')
  const [source, setSource] = useState('manual')
  const [comparison, setComparison] = useState(null)
  const [dismissed, setDismissed] = useState({})
  const [choice, setChoice] = useState(null)
  const [answer, setAnswer] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [speechInfo, setSpeechInfo] = useState(null)
  const [confirmLeave, setConfirmLeave] = useState(false)
  const recorder = useRecorder()
  const task = useRef(null)
  const mounted = useRef(true)
  const heading = useRef(null)
  const started = useRef(Date.now())
  const reported = useRef(false)

  useEffect(() => {
    mounted.current = true
    function beforeUnload(event) { if (!reported.current) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', beforeUnload)
    return () => { mounted.current = false; task.current?.abort(); window.removeEventListener('beforeunload', beforeUnload) }
  }, [])
  useEffect(() => { heading.current?.focus() }, [step])

  // A replacement recording must never inherit feedback from the old audio.
  useEffect(() => {
    setText('')
    setSource('manual')
    setComparison(null)
    setDismissed({})
    setSpeechInfo(null)
  }, [recorder.blob])

  async function run(label, action) {
    if (task.current) return
    const controller = new AbortController()
    task.current = controller
    setBusy(label)
    setError('')
    try {
      await action(controller.signal)
    } catch (failure) {
      if (mounted.current) setError(failure.message)
    } finally {
      task.current = null
      if (mounted.current) setBusy('')
    }
  }

  function transcribe() {
    run('Transcribing on your computer...', async signal => {
      const result = await api(`/transcribe?language=${passage.language}`, { method: 'POST', body: recorder.blob, headers: { 'Content-Type': recorder.blob.type || 'application/octet-stream' }, timeoutMs: 300000, signal })
      if (!mounted.current) return
      setText(result.text)
      setSource('speech')
      setSpeechInfo(result)
      setComparison(null)
      setDismissed({})
      setStep(1)
    })
  }

  function compare() {
    run('Comparing words...', async signal => {
      const result = await postJson('/compare', { passage_id: passage.id, transcript: text }, { signal })
      if (!mounted.current) return
      setComparison(result)
      setDismissed({})
    })
  }

  function checkAnswer() {
    run('Checking your answer...', async signal => {
      const result = await postJson('/exercise', { passage_id: passage.id, choice }, { signal })
      if (mounted.current) setAnswer(result)
    })
  }

  function finish() {
    if (reported.current) return
    reported.current = true
    onFinish({ id: crypto.randomUUID(), passageId: passage.id, title: passage.title, language: passage.language, split: passage.split, mode: source, compared: Boolean(comparison), wordDifferenceRate: comparison?.word_difference_rate ?? null, suggestions: comparison?.differences.length ?? null, kept: comparison ? comparison.differences.filter(item => !dismissed[item.id]).length : null, exerciseCorrect: answer.correct, seconds: Math.round((Date.now() - started.current) / 1000), completedAt: new Date().toISOString() })
    setStep(3)
  }

  function updateText(value) {
    setText(value)
    setComparison(null)
    setDismissed({})
    if (source === 'speech') setSource('speech-edited')
  }

  const kept = comparison?.differences.filter(item => !dismissed[item.id]).length ?? 0
  return <div className="session">
    <div className="session-top"><ol className="session-steps" aria-label="Session steps">{STEPS.map((label, index) => <li key={label} aria-current={step === index ? 'step' : undefined} className={index <= step ? 'step-active' : ''}><span>{index + 1}</span>{label}</li>)}</ol>{step < 3 && <button className="text-button" onClick={() => setConfirmLeave(true)}>Leave session</button>}</div>
    {confirmLeave && <div className="notice-box" role="alert"><p>This session has not been saved. Leave and discard it?</p><div className="button-row"><button className="secondary-button" onClick={() => setConfirmLeave(false)}>Keep reading</button><button className="secondary-button" onClick={onLeave}>Discard session</button></div></div>}
    {error && <p className="error-message" role="alert">{error}</p>}
    {busy && <div className="notice-box" role="status"><p>{busy}</p>{busy.startsWith('Transcribing') && <><p>The first request also loads the model. Keep this tab open.</p><button className="text-button" onClick={() => task.current?.abort()}>Cancel request</button></>}</div>}

    {step === 0 && <div className="reading-layout">
      <section className="reading-card"><div className="card-toolbar"><span className="passage-label">{passage.language === 'en' ? 'English' : 'Greek'} / {passage.split === 'evaluation' ? 'Unseen check' : 'Practice'}</span><div className="size-picker" role="group" aria-label="Text size"><button aria-label="Smaller text" disabled={size === 0} onClick={() => setSize(value => value - 1)}>A−</button><button aria-label="Larger text" disabled={size === 2} onClick={() => setSize(value => value + 1)}>A+</button></div></div><article className={`passage text-size-${size}`} lang={passage.language}><div className="passage-meta"><span>{passage.category}</span></div><h1 className="passage-title" ref={heading} tabIndex={-1}>{passage.title}</h1><div className="page-rule" />{passage.text.split('\n\n').map(paragraph => <p key={paragraph}>{paragraph}</p>)}</article></section>
      <aside className="reading-aside"><section className="record-card"><h2>Read aloud</h2><p>Record up to two minutes. Audio is processed on this computer.</p><p className="recording-clock" role="status">{recorder.recording ? `Recording: ${recorder.seconds}s / 120s` : recorder.pending ? 'Waiting for microphone permission...' : 'Microphone off'}</p>
        {recorder.recording ? <button className="primary-button" onClick={recorder.stop}>Stop recording</button> : <button className="primary-button" disabled={Boolean(busy) || recorder.pending} onClick={recorder.start}>{recorder.blob ? 'Record again' : 'Start recording'}</button>}
        <label className="file-label">Or choose audio<input type="file" accept="audio/*,.wav,.webm,.ogg,.mp3,.m4a" disabled={recorder.recording || recorder.pending || Boolean(busy)} onChange={event => { recorder.chooseFile(event.target.files?.[0]); event.target.value = '' }} /></label>
        {recorder.error && <p className="error-message" role="alert">{recorder.error}</p>}{recorder.notice && <p role="status">{recorder.notice}</p>}
        {recorder.url && <><audio controls src={recorder.url} aria-label="Your recording" /><a className="download-link" href={recorder.url} download={recorder.blob instanceof File ? recorder.blob.name : `readloops.${recorder.blob.type.includes('mp4') ? 'm4a' : recorder.blob.type.includes('ogg') ? 'ogg' : 'webm'}`}>Save a copy of the recording</a><button className="primary-button" onClick={transcribe} disabled={Boolean(busy) || recorder.recording || recorder.pending}>Transcribe recording</button></>}
        <p className="small-note">Transcripts can be wrong. You will review the words before comparing.</p>
      </section><button className="secondary-button" disabled={Boolean(busy) || recorder.recording || recorder.pending} onClick={() => setStep(1)}>Continue without transcription</button><p className="feature-note">No audio or session is saved automatically.</p></aside>
    </div>}

    {step === 1 && <section className="flow-card"><h1 ref={heading} tabIndex={-1}>Review your reading</h1><p className="muted">Listen again if you recorded. Correct the transcript to match what you actually said, including words you changed or skipped.</p>
      {recorder.url && <audio controls src={recorder.url} aria-label="Replay your reading" />}
      <details><summary>Show the passage</summary><p className="reference-text" lang={passage.language}>{passage.text}</p></details>
      <label className="field-label" htmlFor="transcript">{source.startsWith('speech') ? 'Your transcript' : 'Optional: type the words you actually read'}</label>
      <textarea id="transcript" lang={passage.language} value={text} maxLength={6000} disabled={Boolean(busy)} onChange={event => updateText(event.target.value)} rows={6} placeholder={passage.language === 'en' ? 'Type or correct your transcript here.' : 'Γράψτε ή διορθώστε το κείμενο εδώ.'} />
      {speechInfo && <p className="small-note">Audio: {speechInfo.audio_seconds}s. Local transcription: {speechInfo.processing_seconds}s. {source === 'speech-edited' ? 'Transcript edited by you.' : ''}</p>}
      <button className="secondary-button" disabled={!text.trim() || Boolean(busy)} onClick={compare}>{comparison ? 'Compare again' : 'Compare words'}</button>
      {comparison && <div className="comparison"><h2>{comparison.differences.length ? 'Possible differences' : 'No word differences found'}</h2><p>{comparison.notice}</p><p className="small-note">{comparison.normalization}</p><ul className="difference-list">{comparison.differences.map(item => <li key={item.id} className={dismissed[item.id] ? 'dismissed' : ''}><div><strong>{differenceLabels[item.kind]}</strong><span lang={passage.language}>Passage: {item.expected || '(none)'} / Transcript: {item.heard || '(none)'}</span>{item.reference_index !== null && <small>Passage word {item.reference_index + 1}</small>}</div><label><input type="checkbox" checked={Boolean(dismissed[item.id])} onChange={event => setDismissed(value => ({ ...value, [item.id]: event.target.checked }))} /> Dismiss suggestion</label></li>)}</ul>{comparison.differences.length > 0 && <p>{kept} suggestions kept for review. These are not confirmed reading errors.</p>}</div>}
      <div className="button-row"><button className="secondary-button" disabled={Boolean(busy)} onClick={() => { setStep(0); setError('') }}>Back to reading</button>{comparison ? <button className="primary-button" disabled={Boolean(busy)} onClick={() => setStep(2)}>Continue to exercise</button> : <button className="primary-button" disabled={Boolean(busy)} onClick={() => { setComparison(null); setStep(2) }}>Continue without word comparison</button>}</div>
    </section>}

    {step === 2 && <section className="flow-card"><h1 ref={heading} tabIndex={-1}>A quick exercise</h1><p className="muted">Choose the answer that matches the passage.</p><fieldset className="exercise" lang={passage.language}><legend>{passage.exercise.question}</legend>{passage.exercise.options.map((option, index) => <label className={`answer-option ${choice === index ? 'chosen' : ''}`} key={option}><input type="radio" name="answer" value={index} checked={choice === index} disabled={Boolean(answer) || Boolean(busy)} onChange={() => setChoice(index)} />{option}</label>)}</fieldset>
      {!answer ? <button className="primary-button" disabled={choice === null || Boolean(busy)} onClick={checkAnswer}>Check answer</button> : <><div className={`answer-feedback ${answer.correct ? 'correct' : ''}`} role="status"><h2>{answer.correct ? 'That’s right.' : 'Let’s check the passage.'}</h2><p lang={passage.language}>{answer.explanation}</p></div><button className="primary-button" onClick={finish}>Finish session</button></>}
    </section>}

    {step === 3 && <section className="flow-card completion"><span className="completion-icon"><Icon name="check" /></span><h1 ref={heading} tabIndex={-1}>Reading complete.</h1><p lang={passage.language}>{passage.title}</p><dl className="summary-grid"><div><dt>Language</dt><dd>{passage.language === 'en' ? 'English' : 'Greek'}</dd></div><div><dt>Exercise</dt><dd>{answer.correct ? 'Correct' : 'Reviewed'}</dd></div><div><dt>Word review</dt><dd>{comparison ? `${kept} suggestions kept` : 'Self-review only'}</dd></div></dl><p className="muted">This result stays in this tab until refresh. Word suggestions are not a pronunciation score.</p><button className="primary-button" onClick={onLeave}>Choose another passage</button></section>}
  </div>
}
