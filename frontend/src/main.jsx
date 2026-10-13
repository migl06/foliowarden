import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import { isNative } from './local/net'
import { installLocalApi } from './local/api'
import { startLocalServices } from './local/boot'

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
    startLocalServices()
  }
  createRoot(document.getElementById('root')).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}
