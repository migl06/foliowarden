import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { isNative } from './local/net'
import { installLocalApi } from './local/api'
import { startLocalServices } from './local/boot'
import { dataProblem } from './local/db'
import DataLocked from './DataLocked.jsx'
import { watchChanges } from './cache'
import { startLanguage } from './i18n'
import { carryStorage, flushStorage, handOver } from './storage'
import { askLock, beforeLock, watchLock } from './lock'
import LockScreen from './LockScreen.jsx'
import { ErrorBoundary } from './ErrorBoundary.jsx'

// Phone app: everything runs on the device. Desktop browser: talks to the PC server
// (append ?local=1 once to test the on-device engine in the browser).
const wantLocal = isNative || new URLSearchParams(location.search).has('local') || localStorage.getItem('depot.local') === '1'
if (new URLSearchParams(location.search).has('local')) localStorage.setItem('depot.local', '1')
if (window.DepotBg) {
  // headless background run (Android WorkManager): analyse + notify, no UI
  import('./local/background').then((m) => m.runBackgroundJob())
} else {
  if (wantLocal) {
    installLocalApi()
  } else {
    // PC version: tell the server this tab is open, so it can stop itself after the last tab closes
    const tab = (crypto.randomUUID?.() || String(Math.random())).slice(0, 36)
    const beat = () => fetch('/api/heartbeat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: tab }) }).catch(() => {})
    beat()
    setInterval(beat, 10000)
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') beat() })
    window.addEventListener('pagehide', () => navigator.sendBeacon('/api/heartbeat', new Blob([JSON.stringify({ id: tab, bye: true })], { type: 'application/json' })))
  }
  const root = createRoot(document.getElementById('root'))
  const render = (page) => root.render(<StrictMode><ErrorBoundary outer>{page}</ErrorBoundary></StrictMode>)
  const show = () => {
    watchChanges() // after the local API: it wraps whatever fetch is then
    render(<App />)
  }
  // the language is known before the first picture
  const start = () => startLanguage().then(show)
  if (wantLocal) {
    dataProblem().then((problem) => {
      if (!problem) startLocalServices() // sync and alarms go on behind the lock
      const open = () => {
        watchLock(() => root.unmount())
        return problem ? startLanguage().then(() => render(<DataLocked problem={problem} />)) : start()
      }
      // nobody but this page keeps the app closed here: without an answer it stays closed
      return askLock().then((s) => (s && !s.locked ? open() : startLanguage().then(() => render(<LockScreen onOpen={open} />))))
    })
  }
  else {
    const open = () => {
      watchLock(() => root.unmount())
      beforeLock(flushStorage)
      // views and filters saved under another address are there before the first render reads them
      return carryStorage().then(handOver).then((leaving) => leaving || start())
    }
    askLock().then((s) => (s?.locked ? startLanguage().then(() => render(<LockScreen onOpen={open} />)) : open()))
  }
}
