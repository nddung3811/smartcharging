export function NavIcon({ name }) {
  const paths = {
    map: <><path d="m3 6 5-2 8 3 5-2v15l-5 2-8-3-5 2Z"/><path d="M8 4v15M16 7v15"/></>,
    car: <><path d="m5 11 2-5h10l2 5"/><path d="M3 14h18v5H3z"/><path d="M6 19v2M18 19v2"/></>,
    bolt: <path d="m13 2-8 12h7l-1 8 8-12h-7Z"/>,
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/></>,
    user: <><circle cx="12" cy="8" r="4"/><path d="M4 22a8 8 0 0 1 16 0"/></>,
    dashboard: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
    activity: <path d="M3 12h4l2-7 4 14 2-7h6"/>,
    users: <><circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2"/><path d="M3 21a6 6 0 0 1 12 0M15 15a5 5 0 0 1 6 5"/></>,
    list: <><path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3" cy="6" r="1"/><circle cx="3" cy="12" r="1"/><circle cx="3" cy="18" r="1"/></>,
    chat: <><path d="M21 15a4 4 0 0 1-4 4H8l-5 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/><path d="M8 9h8M8 13h5"/></>,
    close: <path d="m6 6 12 12M18 6 6 18"/>,
    eye: <><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/></>,
    eyeOff: <><path d="m3 3 18 18"/><path d="M10.6 6.2A10.7 10.7 0 0 1 12 6c6.5 0 10 6 10 6a16 16 0 0 1-3 3.8M6.4 6.5C3.5 8.3 2 12 2 12s3.5 6 10 6a10.7 10.7 0 0 0 3-.4"/></>,
    panelCollapse: <><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M9 3v18M16 8l-4 4 4 4"/></>,
    plate: <><rect x="3" y="7" width="18" height="10" rx="2"/><path d="M7 11h10M7 14h6"/></>,
    edit: <><path d="m4 20 4.2-1 10.9-10.9a2.1 2.1 0 0 0-3-3L5.2 16Z"/><path d="m14.8 6.4 2.8 2.8M3 22h18"/></>,
    "chevron-right": <path d="m9 18 6-6-6-6"/>,
    logout: <><path d="M10 17l5-5-5-5M15 12H3"/><path d="M14 3h7v18h-7"/></>,
    mic: <><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4M9 22h6"/></>,
  };
  return <svg className="nav-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name] || paths.dashboard}</svg>;
}

export function LogoMark() {
  return <span className="brand-mark" aria-hidden="true"><span>S</span></span>;
}
