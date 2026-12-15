import { Navigate, Route, Routes } from 'react-router-dom'
import { LoginPage } from './auth/LoginPage'
import { RequireAuth } from './auth/RequireAuth'
import { PartnerUsersPage } from './partner-users/PartnerUsersPage'
import { KnowledgeBasePage } from './knowledge-base/KnowledgeBasePage'
import { PlacesPage } from './places/PlacesPage'
import { AdvertisersPage } from './advertisers/AdvertisersPage'
import { PartnersPage } from './partners/PartnersPage'
import { BroadcastsPage } from './broadcasts/BroadcastsPage'
import { StatsPage } from './stats/StatsPage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth />}>
        <Route path="/stats" element={<StatsPage />} />
        <Route path="/broadcasts" element={<BroadcastsPage />} />
        <Route path="/partners" element={<PartnersPage />} />
        <Route path="/advertisers" element={<AdvertisersPage />} />
        <Route path="/partner-types" element={<Navigate to="/partners" replace />} />
        <Route path="/place-categories" element={<Navigate to="/places?tab=categories" replace />} />
        <Route path="/places" element={<PlacesPage />} />
        <Route path="/knowledge-base" element={<KnowledgeBasePage />} />
        <Route path="/partner-users" element={<PartnerUsersPage />} />
        <Route path="/" element={<Navigate to="/stats" replace />} />
      </Route>
    </Routes>
  )
}

