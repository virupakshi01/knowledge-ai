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
  document_id: string | null // null = "Ask the company" (all documents you can see)
  document_title: string | null
  created_at: string
  updated_at: string
}

// A document excerpt an "Ask the company" answer was based on. [number] appears in the answer.
export interface Source {
  number: number
  document_id: string
  document_title: string
  section: string | null
  similarity: number
  snippet?: string | null // short quote from the document
  cited: boolean
}

export type Feedback = 'up' | 'down'

export interface ChatMessageItem {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: Source[] | null
  follow_ups?: string[] | null
  feedback?: Feedback | null
  created_at: string
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessageItem[]
}

// What the server sends while an answer streams (Server-Sent Events).
export type ChatStreamEvent =
  | { type: 'start'; message_id: string }
  | { type: 'delta'; text: string }
  | { type: 'sources'; sources: Source[] }
  | {
      type: 'done'
      message_id: string
      truncated: boolean
      sources?: Source[] // "Ask the company" only
      follow_ups?: string[]
    }
  | { type: 'error'; message: string }

// Admin Insights page (GET /insights).
export interface Insights {
  days: number
  questions: number
  answered_rate: number | null
  helpful_rate: number | null
  feedback_up: number
  feedback_down: number
  ai_cost_usd: string // Decimal comes as a string
  cost_by_feature: { feature: string; calls: number; cost_usd: string }[]
  unanswered: { question: string; count: number; last_asked: string }[]
  disliked: { question: string; answer: string; rated_at: string }[]
  documents: {
    total: number
    searchable: number
    processing: number
    failed: number
    not_indexed: number
  }
}
