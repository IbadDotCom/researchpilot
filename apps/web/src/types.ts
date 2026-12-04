export interface Citation {
  paper_id: string
  section: string
  page: number
  chunk_id?: string
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: Citation[]
  isStreaming?: boolean
}
