import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { AuthProvider } from './context/AuthProvider'
import { AppRoutes } from './routes/AppRoutes'
import './styles/global.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode><BrowserRouter><AuthProvider><AppRoutes /></AuthProvider></BrowserRouter></StrictMode>,
)
