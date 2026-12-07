/** Decorative, locally rendered vector artwork; no external image requests. */
export function TravelArtwork() {
  return <svg className="travel-artwork" viewBox="0 0 640 580" fill="none" aria-hidden="true">
    <defs>
      <clipPath id="coast"><rect x="55" y="25" width="530" height="515" rx="240" /></clipPath>
      <pattern id="waves" width="52" height="28" patternUnits="userSpaceOnUse">
        <path d="M0 14c13-9 26-9 52 0" stroke="#d3ece4" strokeOpacity=".35" />
      </pattern>
    </defs>
    <g clipPath="url(#coast)">
      <path fill="#d5e3d6" d="M30 0h580v580H30z" />
      <circle cx="420" cy="130" r="58" fill="#edc27a" />
      <path d="M-30 255 170 130l150 120L480 115l175 165v340H-30z" fill="#829e87" />
      <path d="M-40 340c180-175 320-95 370-40s170 55 360-60v350H-40z" fill="#487966" />
      <path d="M90 580c-45-143 55-190 155-205s153-93 345-80v285z" fill="#5faaa1" />
      <path d="M90 580c-45-143 55-190 155-205s153-93 345-80v285z" fill="url(#waves)" />
      <path d="M-10 515c28-160 177-120 218-196s2-136 118-141" stroke="#eee6cf" strokeWidth="33" />
      <path d="M-10 515c28-160 177-120 218-196s2-136 118-141" stroke="#c6bda8" strokeWidth="1.5" strokeDasharray="5 8" />
      <path d="m155 305 31-20 29 20v40h-60z" fill="#f3e8cd" />
      <path d="m148 305 38-28 37 28" stroke="#b67650" strokeWidth="8" strokeLinejoin="round" />
      <path d="M178 322h14v23h-14z" fill="#507569" />
      <path d="m280 210 30-19 27 19v41h-57z" fill="#e9d8b8" />
      <path d="m273 211 37-28 34 28" stroke="#b67650" strokeWidth="8" strokeLinejoin="round" />
      <path d="M301 228h12v23h-12z" fill="#507569" />
      <path d="m430 445 38-70 43 70z" fill="#f5ebd4" />
      <path d="M468 365v100m-34 2h79l-14 14h-51z" stroke="#2b615b" strokeWidth="3" strokeLinejoin="round" />
      <path d="m85 280 18-68 17 68zm-10 20 28-68 28 68z" fill="#244f44" />
      <path d="M103 265v52" stroke="#244f44" strokeWidth="5" />
      <path d="m370 298 17-64 17 64zm-10 16 27-66 27 66z" fill="#244f44" />
      <path d="M387 280v50" stroke="#244f44" strokeWidth="5" />
    </g>
    <path d="M49 172c-24 75-14 139 24 181M567 388c-13 59-42 105-83 140" stroke="#efc982" strokeWidth="1.5" />
    <circle cx="52" cy="169" r="4" fill="#efc982" /><circle cx="482" cy="529" r="4" fill="#efc982" />
    <path d="m525 55 10-10 10 10m-10-10v28M69 421l-8 8m-7-8 8 8" stroke="#f2d394" strokeWidth="1.5" />
  </svg>
}
