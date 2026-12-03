import React from 'react'
export { LoopIcon, PandaIllustration } from './PandaArtwork.jsx'

export function Icon({ name, ...props }) {
  const paths = {
    book: <><path d="M12 6C9 4 6 4 3 5v15c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Z" /><path d="M12 6v15M6.5 9h2M15.5 9h2M6.5 13h2M15.5 13h2" /></>,
    progress: <><rect x="3" y="13" width="4" height="8" rx="1" fill="#FFC800" stroke="#FFC800" /><rect x="10" y="8" width="4" height="13" rx="1" fill="#FF9600" stroke="#FF9600" /><rect x="17" y="3" width="4" height="18" rx="1" fill="#FFC800" stroke="#FFC800" /></>,
    compare: <><path d="M4 7h15l-4-4M20 17H5l4 4" stroke="#1CB0F6" strokeWidth="3" /><circle cx="5" cy="7" r="2" fill="#1CB0F6" stroke="none" /><circle cx="19" cy="17" r="2" fill="#1CB0F6" stroke="none" /></>,
    lab: <><path d="M9 3v7L4 18c-1 2 0 3 2 3h12c2 0 3-1 2-3l-5-8V3" fill="#F2E5FF" stroke="#A568CC" /><path d="m7 15-2 4h14l-2-4Z" fill="#CE82FF" stroke="none" /><path d="M8 3h8" stroke="#A568CC" /><circle cx="11" cy="13" r="1" fill="#A568CC" stroke="none" /></>,
    settings: <><path d="M4 7h16M4 17h16" /><circle cx="9" cy="7" r="3" /><circle cx="16" cy="17" r="3" /></>,
    sound: <><path d="M4 10v4h4l5 4V6l-5 4H4Z" /><path d="M17 8c2 2 2 6 0 8M20 5c4 4 4 10 0 14" /></>,
    focus: <><path d="M8 3H3v5M16 3h5v5M3 16v5h5M21 16v5h-5" /><circle cx="12" cy="12" r="3" /></>,
    close: <path d="m6 6 12 12M6 18 18 6" />,
    check: <path d="m5 12 4 4L19 6" />,
  }
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name] || paths.book}</svg>
}
