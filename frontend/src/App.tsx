import { Navigate, Route, Routes } from 'react-router-dom'
import { PicksPage } from './pages/PicksPage'
import { StockDetailPage } from './pages/StockDetailPage'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<PicksPage />} />
      <Route path="/stock/:symbol" element={<StockDetailPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
