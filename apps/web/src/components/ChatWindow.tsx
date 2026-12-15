import { useState, useRef, useEffect } from 'react'
import type { Message, Citation } from '../types'
import MessageBubble from './MessageBubble'

interface Props {
  messages: Message[]
  isLoading: boolean
  citations: Citation[]
  selectedIndex: number | null
  onSelect: (index: number) => void
  onSend: (q: string) => void
  cacheHit?: boolean
  similarity?: number
}

export default function ChatWindow({
  messages,
  isLoading,
  citations,
  selectedIndex,
  onSelect,
  onSend,
  cacheHit,
  similarity
}: Props) {
  const [input, setInput] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!input.trim() || isLoading) return
    onSend(input.trim())
    setInput('')
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {cacheHit && (
          <div className="bg-amber-50 border border-amber-200 text-amber-800 text-xs px-3 py-1 rounded mb-2">
            ⚡ Cached answer (similarity: {(similarity ?? 0).toFixed(2)})
          </div>
        )}
        {messages.map(m => <MessageBubble key={m.id} message={m} />)}
        <div ref={bottomRef} />
      </div>
      <form onSubmit={handleSubmit} className="border-t p-4 flex gap-2">
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          placeholder="Ask about a paper..."
          className="flex-1 border rounded-lg px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-500"
          disabled={isLoading}
        />
        <button
          type="submit"
          disabled={isLoading || !input.trim()}
          className="bg-blue-600 text-white px-4 py-2 rounded-lg disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </div>
  )
}
