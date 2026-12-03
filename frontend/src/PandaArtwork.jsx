import React from 'react'

// Original ReadLoops artwork, bundled locally with the application.
export function LoopIcon() {
  return <img src={`${import.meta.env.BASE_URL}panda.svg`} width="48" height="48" alt="" aria-hidden="true" />
}

export function PandaIllustration() {
  return <svg className="panda-illustration" viewBox="0 0 280 220" fill="none" aria-hidden="true">
    <circle cx="140" cy="109" r="91" fill="#FFFFFF" fillOpacity=".65" />
    <ellipse cx="140" cy="202" rx="82" ry="9" fill="#58A700" fillOpacity=".16" />
    <ellipse cx="140" cy="156" rx="57" ry="48" fill="#4B4B4B" />
    <ellipse cx="140" cy="154" rx="38" ry="37" fill="#FFFFFF" />
    <ellipse cx="108" cy="194" rx="23" ry="14" fill="#4B4B4B" />
    <ellipse cx="172" cy="194" rx="23" ry="14" fill="#4B4B4B" />
    <g transform="translate(68 12) scale(2.25)">
      <circle cx="17" cy="18" r="11" fill="#4B4B4B" />
      <circle cx="47" cy="18" r="11" fill="#4B4B4B" />
      <path d="M8 36C8 22 18 15 32 15S56 22 56 36C56 50 46 57 32 57S8 50 8 36Z" fill="#FFFFFF" />
      <ellipse cx="22" cy="34" rx="7" ry="9" transform="rotate(25 22 34)" fill="#4B4B4B" />
      <ellipse cx="42" cy="34" rx="7" ry="9" transform="rotate(-25 42 34)" fill="#4B4B4B" />
      <ellipse cx="24" cy="32" rx="2.5" ry="3.5" fill="#FFFFFF" />
      <ellipse cx="40" cy="32" rx="2.5" ry="3.5" fill="#FFFFFF" />
      <path d="M28 41Q32 38 36 41Q36 45 32 45Q28 45 28 41Z" fill="#4B4B4B" />
      <path d="M27 47Q32 52 37 47" stroke="#4B4B4B" strokeWidth="2.5" strokeLinecap="round" />
      <ellipse cx="15" cy="43" rx="4" ry="2" fill="#FF4B4B" fillOpacity=".25" />
      <ellipse cx="49" cy="43" rx="4" ry="2" fill="#FF4B4B" fillOpacity=".25" />
      <path d="M31 17C29 9 34 6 41 7C40 14 37 18 31 17Z" fill="#89E219" />
    </g>
    <path d="M91 148Q116 141 140 153Q164 141 189 148V192Q164 185 140 198Q116 185 91 192Z" fill="#1899D6" />
    <path d="M91 142Q116 135 140 147Q164 135 189 142V186Q164 179 140 192Q116 179 91 186Z" fill="#1CB0F6" />
    <path d="M99 140Q119 138 140 149Q161 138 181 140V178Q161 176 140 187Q119 176 99 178Z" fill="#FFFFFF" />
    <path d="M140 149v38" stroke="#84D8FF" strokeWidth="3" />
    <path d="m108 151 22 5m-22 5 22 5m20-10 22-5m-22 15 22-5" stroke="#84D8FF" strokeWidth="3" strokeLinecap="round" />
    <path d="M164 139v19l6-4 6 2v-18Z" fill="#FFC800" />
    <ellipse cx="91" cy="165" rx="12" ry="16" transform="rotate(-15 91 165)" fill="#4B4B4B" />
    <ellipse cx="189" cy="165" rx="12" ry="16" transform="rotate(15 189 165)" fill="#4B4B4B" />
  </svg>
}
