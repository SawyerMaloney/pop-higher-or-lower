import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import AfricaGame from './AfricaGame.tsx'
import Landing from './Landing.tsx'

const Root =
  window.location.hostname === 'deignan.dev'
    ? Landing
    : window.location.pathname.startsWith('/africa') ||
        window.location.hostname.startsWith('africa.')
      ? AfricaGame
      : App

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
