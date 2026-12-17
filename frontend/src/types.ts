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
  department_id: string | null
  owner_id: string
  created_at: string
  updated_at: string
}
