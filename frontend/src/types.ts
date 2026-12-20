// Shapes of the JSON the backend returns. They mirror the Pydantic schemas in backend/app/schemas.

export type UserRole = 'employee' | 'department_admin' | 'org_admin'

export interface User {
  id: string
  organization_id: string
  department_id: string | null
  email: string
  full_name: string
  role: UserRole
  is_active: boolean
  created_at: string
}

export interface Department {
  id: string
  name: string
  created_at: string
}

export type Visibility = 'all_staff' | 'department'

export interface DocumentItem {
  id: string
  title: string
  filename: string
  content_type: string
  size_bytes: number
  version: number
  visibility: Visibility
  status: 'uploaded' | 'processing' | 'ready' | 'failed'
  summary: string | null
  tags: string[] | null
  processing_error: string | null
  chunk_count: number // sections indexed for search; 0 = not searchable yet
  department_id: string | null
  owner_id: string
  created_at: string
  updated_at: string
}

export interface Conversation {
  id: string
  title: string
  document_id: string
  document_title: string
  created_at: string
  updated_at: string
}

export interface ChatMessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessageItem[]
}

// What the server sends while an answer streams (Server-Sent Events).
export type ChatStreamEvent =
  | { type: 'start'; message_id: string }
  | { type: 'delta'; text: string }
  | { type: 'done'; message_id: string; truncated: boolean }
  | { type: 'error'; message: string }
