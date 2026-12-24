import { Navigate, Route, Routes } from 'react-router'
import { RequireAdmin, RequireAuth, RequireOrgAdmin } from './auth/guards'
import { Layout } from './components/Layout'
import { AskPage } from './pages/AskPage'
import { ChatPage } from './pages/ChatPage'
import { ChatsPage } from './pages/ChatsPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { InsightsPage } from './pages/InsightsPage'
import { LoginPage } from './pages/LoginPage'
import { UploadPage } from './pages/UploadPage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      {/* Everything below needs a logged-in user and shows the sidebar. */}
      <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route path="/" element={<AskPage />} />
          <Route path="/ask" element={<Navigate to="/" replace />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/chats" element={<ChatsPage />} />
          <Route path="/chats/:conversationId" element={<ChatPage />} />
          <Route element={<RequireAdmin />}>
            <Route path="/upload" element={<UploadPage />} />
          </Route>
          <Route element={<RequireOrgAdmin />}>
            <Route path="/insights" element={<InsightsPage />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
