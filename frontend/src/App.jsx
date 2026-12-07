import { Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import ShipmentDetailPage from './pages/ShipmentDetailPage'
import LaneAnalyticsPage from './pages/LaneAnalyticsPage'
import MitigationApprovalPage from './pages/MitigationApprovalPage'
import Layout from './components/Layout'

function PrivateRoute({ children }) {
  const { token, loading } = useAuth()
  if (loading) return <div className="spinner" />
  return token ? children : <Navigate to="/login" replace />
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<PrivateRoute><Layout /></PrivateRoute>}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="shipments/:id" element={<ShipmentDetailPage />} />
        <Route path="lanes" element={<LaneAnalyticsPage />} />
        <Route path="approvals" element={<MitigationApprovalPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}
