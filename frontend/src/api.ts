// Every call to the backend goes through this file.
import type {
  ChatStreamEvent,
  Conversation,
  ConversationDetail,
  ChatMessageItem,
  Department,
  DocumentItem,
  Feedback,
  Insights,
  Source,
  User,
} from './types'

// Dev-only: set VITE_MOCK_API=true in frontend/.env.local to click through the UI
// with canned data when the FastAPI backend isn't running. Never set in production.
const MOCK = import.meta.env.VITE_MOCK_API === 'true'

const TOKEN_KEY = 'knowledge-ai-token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// FastAPI errors look like {"detail": "..."} or, for validation (422), {"detail": [{msg: "..."}]}.
async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json()
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail)) {
      return body.detail.map((d: { msg: string }) => d.msg).join(', ')
    }
  } catch {
    // not JSON
  }
  return response.statusText || `Request failed (${response.status})`
}

// fetch + the login token + error handling.
async function request(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const response = await fetch(`/api${path}`, { ...options, headers })
  if (response.status === 401) tokenStore.clear() // expired or invalid token
  if (!response.ok) throw new ApiError(response.status, await readError(response))
  return response
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await request(path, options)
  return (await response.json()) as T
}

function jsonBody(data: unknown): RequestInit {
  return { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

// Read a Server-Sent Events response as it arrives. The browser's EventSource can't send
// an Authorization header or a POST body, so we read the stream from fetch ourselves.
// Events are separated by a blank line; each has "event: <name>" and "data: <json>" lines.
async function readEventStream(response: Response, onEvent: (event: ChatStreamEvent) => void) {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    let end: number
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      let name = 'message'
      let data = ''
      for (const line of block.split('\n')) {
        if (line.startsWith('event: ')) name = line.slice(7)
        else if (line.startsWith('data: ')) data += line.slice(6)
      }
      if (data) onEvent({ type: name, ...JSON.parse(data) } as ChatStreamEvent)
    }
  }
}

export const api = MOCK ? mockApi() : realApi()

function realApi() {
  return {
    // OAuth2 login expects a form with "username" and "password", not JSON.
    login: (email: string, password: string) =>
      requestJson<{ access_token: string }>('/auth/login', {
        method: 'POST',
        body: new URLSearchParams({ username: email, password }),
      }),

    me: () => requestJson<User>('/auth/me'),

    listDocuments: () => requestJson<DocumentItem[]>('/documents'),

    listDepartments: () => requestJson<Department[]>('/departments'),

    // FormData = multipart upload. Don't set Content-Type: the browser adds it with the boundary.
    uploadDocument: (form: FormData) =>
      requestJson<DocumentItem>('/documents', { method: 'POST', body: form }),

    deleteDocument: async (id: string) => {
      await request(`/documents/${id}`, { method: 'DELETE' })
    },

    // Ask the backend to run the AI summary again (e.g. after a failure).
    reprocessDocument: (id: string) =>
      requestJson<DocumentItem>(`/documents/${id}/process`, { method: 'POST' }),

    // Org admins: re-summarize and re-index every document.
    reindexAll: () => requestJson<{ scheduled: number }>('/documents/reindex', { method: 'POST' }),

    // Upload a new version of a document (same title, visibility and department).
    replaceFile: (id: string, file: File) => {
      const form = new FormData()
      form.append('file', file)
      return requestJson<DocumentItem>(`/documents/${id}/file`, { method: 'PUT', body: form })
    },

    // Org admins: usage, answer quality, cost and document health.
    getInsights: (days: number) => requestJson<Insights>(`/insights?days=${days}`),

    // documentId null = "Ask the company": questions answered from all your documents.
    createConversation: (documentId: string | null) =>
      requestJson<Conversation>('/conversations', {
        method: 'POST',
        ...jsonBody({ document_id: documentId }),
      }),

    // Thumbs up / down on an answer; null removes it.
    setFeedback: (conversationId: string, messageId: string, rating: Feedback | null) =>
      requestJson<ChatMessageItem>(`/conversations/${conversationId}/messages/${messageId}/feedback`, {
        method: 'PUT',
        ...jsonBody({ rating }),
      }),

    listConversations: () => requestJson<Conversation[]>('/conversations'),

    getConversation: (id: string) => requestJson<ConversationDetail>(`/conversations/${id}`),

    deleteConversation: async (id: string) => {
      await request(`/conversations/${id}`, { method: 'DELETE' })
    },

    // Ask a question; onEvent is called for each streamed event. Abort with `signal` to stop.
    sendMessage: async (
      conversationId: string,
      content: string,
      onEvent: (event: ChatStreamEvent) => void,
      signal?: AbortSignal,
    ) => {
      const response = await request(`/conversations/${conversationId}/messages`, {
        method: 'POST',
        ...jsonBody({ content }),
        signal,
      })
      await readEventStream(response, onEvent)
    },

    // A plain <a href> can't send the Authorization header, so fetch the file as a blob
    // and click a temporary link to save it.
    downloadDocument: async (document: DocumentItem) => {
      const response = await request(`/documents/${document.id}/download`)
      const url = URL.createObjectURL(await response.blob())
      const link = window.document.createElement('a')
      link.href = url
      link.download = document.filename
      link.click()
      URL.revokeObjectURL(url)
    },
  }
}

// Canned data for UI testing without a backend. Logs in as an org_admin regardless of
// what's typed, so every page (including admin-only ones) is reachable.
function mockApi() {
  const mockUser: User = {
    id: 'mock-user-1',
    organization_id: 'mock-org-1',
    department_id: null,
    email: 'admin@example.com',
    full_name: 'Mock Admin',
    role: 'org_admin',
    is_active: true,
    created_at: new Date().toISOString(),
  }

  const mockDepartments: Department[] = [
    { id: 'dept-1', name: 'Engineering', created_at: new Date().toISOString() },
    { id: 'dept-2', name: 'Sales', created_at: new Date().toISOString() },
  ]

  const mockDocuments: DocumentItem[] = [
    {
      id: 'doc-1',
      title: 'Employee Handbook',
      filename: 'handbook.pdf',
      content_type: 'application/pdf',
      size_bytes: 245_760,
      version: 2,
      visibility: 'all_staff',
      status: 'ready',
      summary:
        'Company-wide rules for leave, working hours, expenses and conduct. Written for all employees.',
      tags: ['policies', 'leave', 'expenses'],
      processing_error: null,
      chunk_count: 42,
      department_id: null,
      owner_id: mockUser.id,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    },
    {
      id: 'doc-2',
      title: 'Engineering Runbook',
      filename: 'runbook.md',
      content_type: 'text/markdown',
      size_bytes: 12_340,
      version: 1,
      visibility: 'department',
      status: 'failed',
      summary: null,
      tags: null,
      processing_error: 'The AI service is busy. Try again in a few minutes',
      chunk_count: 0,
      department_id: 'dept-1',
      owner_id: mockUser.id,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    },
  ]

  const mockConversations: ConversationDetail[] = []

  return {
    login: async (_email: string, _password: string) => ({ access_token: 'mock-token' }),

    me: async () => mockUser,

    listDocuments: async () => mockDocuments,

    listDepartments: async () => mockDepartments,

    uploadDocument: async (form: FormData): Promise<DocumentItem> => {
      const file = form.get('file') as File
      const doc: DocumentItem = {
        id: `doc-${mockDocuments.length + 1}`,
        title: (form.get('title') as string) || file.name,
        filename: file.name,
        content_type: file.type || 'application/octet-stream',
        size_bytes: file.size,
        version: 1,
        visibility: (form.get('visibility') as DocumentItem['visibility']) ?? 'all_staff',
        status: 'ready',
        summary: `Mock summary of ${file.name}.`,
        tags: ['mock'],
        processing_error: null,
        chunk_count: 3,
        department_id: (form.get('department_id') as string) || null,
        owner_id: mockUser.id,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      }
      mockDocuments.push(doc)
      return doc
    },

    deleteDocument: async (id: string) => {
      const index = mockDocuments.findIndex((d) => d.id === id)
      if (index !== -1) mockDocuments.splice(index, 1)
    },

    reprocessDocument: async (id: string): Promise<DocumentItem> => {
      const doc = mockDocuments.find((d) => d.id === id)!
      Object.assign(doc, {
        status: 'ready',
        summary: `Mock summary of ${doc.filename}.`,
        tags: ['mock'],
        processing_error: null,
        chunk_count: 3,
      })
      return doc
    },

    reindexAll: async () => ({ scheduled: mockDocuments.length }),

    replaceFile: async (id: string, file: File): Promise<DocumentItem> => {
      const doc = mockDocuments.find((d) => d.id === id)!
      Object.assign(doc, {
        filename: file.name,
        size_bytes: file.size,
        version: doc.version + 1,
        updated_at: new Date().toISOString(),
      })
      return doc
    },

    getInsights: async (days: number): Promise<Insights> => ({
      days,
      questions: 1284,
      answered_rate: 0.91,
      helpful_rate: 0.87,
      feedback_up: 412,
      feedback_down: 61,
      ai_cost_usd: '14.20',
      cost_by_feature: [
        { feature: 'ask', calls: 1170, cost_usd: '9.80' },
        { feature: 'document_insights', calls: 128, cost_usd: '3.70' },
        { feature: 'chat', calls: 114, cost_usd: '0.50' },
        { feature: 'ask_search', calls: 1284, cost_usd: '0.15' },
        { feature: 'document_indexing', calls: 128, cost_usd: '0.05' },
      ],
      unanswered: [
        { question: 'Parental leave for contractors?', count: 12, last_asked: new Date().toISOString() },
        { question: 'Company car policy', count: 7, last_asked: new Date().toISOString() },
        { question: 'Gym membership discount', count: 4, last_asked: new Date().toISOString() },
      ],
      disliked: [
        { question: 'How do I set up the VPN on Linux?', answer: 'Install the client from the IT portal…', rated_at: new Date().toISOString() },
        { question: 'When are bonuses paid?', answer: 'Bonuses are paid in March [1]…', rated_at: new Date().toISOString() },
      ],
      documents: { total: 128, searchable: 121, processing: 2, failed: 1, not_indexed: 4 },
    }),

    downloadDocument: async (document: DocumentItem) => {
      window.alert(`Mock mode: would download "${document.filename}" here.`)
    },

    createConversation: async (documentId: string | null): Promise<Conversation> => {
      const doc = mockDocuments.find((d) => d.id === documentId)
      const now = new Date().toISOString()
      const conversation: ConversationDetail = {
        id: `chat-${mockConversations.length + 1}`,
        title: doc?.title ?? 'Ask the company',
        document_id: doc?.id ?? null,
        document_title: doc?.title ?? null,
        created_at: now,
        updated_at: now,
        messages: [],
      }
      mockConversations.unshift(conversation)
      return conversation
    },

    listConversations: async (): Promise<Conversation[]> => mockConversations,

    setFeedback: async (conversationId: string, messageId: string, rating: Feedback | null) => {
      const conversation = mockConversations.find((c) => c.id === conversationId)!
      const message = conversation.messages.find((m) => m.id === messageId)!
      message.feedback = rating
      return message
    },

    getConversation: async (id: string): Promise<ConversationDetail> =>
      mockConversations.find((c) => c.id === id)!,

    deleteConversation: async (id: string) => {
      const index = mockConversations.findIndex((c) => c.id === id)
      if (index !== -1) mockConversations.splice(index, 1)
    },

    // Streams a canned answer word by word, like the real server.
    sendMessage: async (
      conversationId: string,
      content: string,
      onEvent: (event: ChatStreamEvent) => void,
      signal?: AbortSignal,
    ) => {
      const conversation = mockConversations.find((c) => c.id === conversationId)!
      const now = () => new Date().toISOString()
      conversation.messages.push({ id: `m-${Date.now()}`, role: 'user', content, created_at: now() })
      onEvent({ type: 'start', message_id: 'mock' })
      const askCompany = conversation.document_id === null
      if (askCompany && conversation.title === 'Ask the company') conversation.title = content
      const sources: Source[] = askCompany
        ? [
            { number: 1, document_id: 'doc-1', document_title: 'Employee Handbook', section: 'Leave › Annual leave (Page 4)', similarity: 0.82, snippet: 'Full-time employees receive 25 days of paid annual leave per calendar year, in addition to public holidays.', cited: true },
            { number: 2, document_id: 'doc-1', document_title: 'Employee Handbook', section: 'Leave › Carry-over (Page 5)', similarity: 0.74, snippet: 'Up to 5 unused days carry over to the following year and must be taken by March 31.', cited: true },
          ]
        : []
      if (askCompany) onEvent({ type: 'sources', sources })
      const answer = askCompany
        ? 'Employees get **25 days** of paid leave per year [1].\n\n- Up to **5 unused days** carry over to next year [2].\n- Carried-over days must be used by **March 31** [2].'
        : `Mock answer about "${conversation.document_title}": the document says employees get 25 days of leave, and up to 5 unused days carry over.`
      const followUps = askCompany ? ['How do I request leave?', 'Who approves carry-over?'] : []
      for (const word of answer.split(' ')) {
        if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
        await new Promise((resolve) => setTimeout(resolve, 40))
        onEvent({ type: 'delta', text: word + ' ' })
      }
      const id = `m-${Date.now()}`
      conversation.messages.push({
        id,
        role: 'assistant',
        content: answer,
        sources,
        follow_ups: followUps,
        created_at: now(),
      })
      onEvent({ type: 'done', message_id: id, truncated: false, sources, follow_ups: followUps })
    },
  }
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong'
}
