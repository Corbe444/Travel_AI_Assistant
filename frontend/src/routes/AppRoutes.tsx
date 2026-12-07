import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router'
import { useAuth } from '../hooks/useAuth'
import { SessionGate } from '../components/SessionGate'
import { AppLayout } from '../layouts/AppLayout'
import { AuthLayout } from '../layouts/AuthLayout'
import { AuthPage } from '../pages/AuthPage'
import { ChatPage } from '../pages/ChatPage'
import { BookingsPage } from '../pages/BookingsPage'

function ProtectedRoute() {
  const { status } = useAuth()
  const location = useLocation()
  if (status === 'checking' || status === 'unavailable') return <SessionGate />
  return status === 'authenticated' ? <Outlet /> : <Navigate to="/login" replace state={{ from: location.pathname }} />
}

function PublicRoute() {
  const { status } = useAuth()
  const { state } = useLocation()
  const from = state !== null && typeof state === 'object' && 'from' in state ? state.from : null
  if (status === 'checking' || status === 'unavailable') return <SessionGate />
  return status === 'authenticated' ? <Navigate to={from === '/bookings' ? '/bookings' : '/chat'} replace /> : <Outlet />
}

export function AppRoutes() {
  return <Routes>
    <Route element={<PublicRoute />}><Route element={<AuthLayout />}>
      <Route path="/login" element={<AuthPage key="login" />} />
      <Route path="/register" element={<AuthPage key="register" registering />} />
    </Route></Route>
    <Route element={<ProtectedRoute />}><Route element={<AppLayout />}>
      <Route path="/chat" element={<ChatPage />} />
      <Route path="/bookings" element={<BookingsPage />} />
    </Route></Route>
    <Route path="*" element={<Navigate to="/chat" replace />} />
  </Routes>
}
