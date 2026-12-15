import { Navigate, Route, Routes } from 'react-router-dom'
import { LoginPage } from './auth/LoginPage'
import { RequireAuth } from './auth/RequireAuth'
import { DashboardPage } from './dashboard/DashboardPage'
import { DealPage } from './deals/DealPage'
import { DealsPage } from './deals/DealsPage'
import { PackagesPage } from './packages/PackagesPage'
import { TasksPage } from './tasks/TasksPage'
import { UsersPage } from './users/UsersPage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route path="/" element={<DealsPage />} />
        <Route path="/deals/:dealId" element={<DealPage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/packages" element={<PackagesPage />} />
        <Route path="/users" element={<UsersPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
