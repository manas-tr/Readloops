import React, { useId } from 'react'

// Original vector artwork. No image generator, icon service, or remote assets.
export function LoopIcon() {
  const gradientId = useId()
  return <svg viewBox="0 0 48 48" fill="none" aria-hidden="true">
    <defs><linearGradient id={gradientId} x1="8" y1="4" x2="42" y2="47" gradientUnits="userSpaceOnUse"><stop stopColor="#ff9bd3" /><stop offset=".5" stopColor="#f354ac" /><stop offset="1" stopColor="#d82f7e" /></linearGradient></defs>
    <rect x="3" y="3" width="42" height="42" rx="14" fill={`url(#${gradientId})`} />
    <path d="M13 17c5-2 8-1 11 2 3-3 6-4 11-2v17c-5-2-8-1-11 1-3-2-6-3-11-1V17Z" fill="white" />
    <path d="M24 19v16" stroke="#ef68af" strokeWidth="2" />
  </svg>
}

export function Icon({ name, ...props }) {
  const paths = {
    book: <><path d="M12 6C9 4 6 4 3 5v15c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Z" /><path d="M12 6v15M6.5 9h2M15.5 9h2M6.5 13h2M15.5 13h2" /></>,
    settings: <><path d="M4 7h16M4 17h16" /><circle cx="9" cy="7" r="3" /><circle cx="16" cy="17" r="3" /></>,
    sound: <><path d="M4 10v4h4l5 4V6l-5 4H4Z" /><path d="M17 8c2 2 2 6 0 8M20 5c4 4 4 10 0 14" /></>,
    focus: <><path d="M8 3H3v5M16 3h5v5M3 16v5h5M21 16v5h-5" /><circle cx="12" cy="12" r="3" /></>,
    close: <path d="m6 6 12 12M6 18 18 6" />,
    check: <path d="m5 12 4 4L19 6" />,
  }
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...props}>{paths[name] || paths.book}</svg>
}

export function BookIllustration() {
  const gradientId = useId()
  return <svg className="book-illustration" viewBox="0 0 280 190" fill="none" aria-hidden="true">
    <defs><linearGradient id={gradientId} x1="87" y1="45" x2="210" y2="160" gradientUnits="userSpaceOnUse"><stop stopColor="#ff83c8" /><stop offset="1" stopColor="#ed439b" /></linearGradient></defs>
    <ellipse cx="143" cy="165" rx="81" ry="9" fill="#d896c2" fillOpacity=".2" />
    <circle cx="142" cy="91" r="71" fill="white" fillOpacity=".55" />
    <g transform="rotate(-10 140 100)">
      <path d="M67 57c26-6 51-1 73 13 22-14 47-19 73-13v95c-26-5-51 0-73 13-22-13-47-18-73-13V57Z" fill="#bd286d" />
      <path d="M65 49c28-6 53 0 75 14 22-14 47-20 75-14v96c-28-6-53 0-75 14-22-14-47-20-75-14V49Z" fill={`url(#${gradientId})`} />
      <path d="M76 42c24-3 44 3 64 16 20-13 40-19 64-16v90c-24-3-44 3-64 16-20-13-40-19-64-16V42Z" fill="#fffefa" />
      <path d="M140 58v90c20-13 40-19 64-16V42c-24-3-44 3-64 16Z" fill="#fff0f7" />
      <path d="M140 58v89" stroke="#f6c7df" strokeWidth="3" />
      <path d="M89 64c13 0 24 4 36 10M89 79c13 0 24 4 36 10M89 94c13 0 21 3 30 7M155 74c12-6 23-10 36-10M155 89c12-6 23-10 36-10M155 104c12-6 20-9 29-10" stroke="#e4bfd2" strokeWidth="5" strokeLinecap="round" />
      <path d="M173 43v31l8-7 8 2V40" fill="#a6e65a" />
    </g>
  </svg>
}
