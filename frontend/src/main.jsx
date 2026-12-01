import React from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/nunito'
import '@fontsource-variable/noto-sans'
import { App } from './App.jsx'
import './styles.css'
import './session.css'

createRoot(document.getElementById('root')).render(
  <React.StrictMode><App /></React.StrictMode>,
)
import './persistence.css'
