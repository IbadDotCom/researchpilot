import { useState } from 'react'
import { useStream } from './hooks/useStream'
import ChatWindow from './components/ChatWindow'
import CitationPanel from './components/CitationPanel'
import type { Citation } from './types'

export default function App() {
  const { messages, isLoading, send } = useStream()
  const [citations, setCitations] = useState<Citation[]>([])
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)

  // Extract citations from the last assistant message
  const lastAssistant = [...messages]
    .reverse()
    .find(m => m.role === 'assistant')

  const latestCitations = lastAssistant?.citations ?? []

  return (
    <div className="h-screen flex flex-col">
      <header className="bg-white shadow px-4 py-3 flex items-center gap-2">
        <h1 className="text-xl font-bold">ResearchPilot</h1>
        <span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded">
          Dev
        </span>
      </header>
      <div className="flex-1 flex overflow-hidden">
        <div className="w-3/4 border-r border-gray-200 flex flex-col">
          <ChatWindow
            messages={messages}
            isLoading={isLoading}
            citations={latestCitations}
            selectedIndex={selectedIndex}
            onSelect={setSelectedIndex}
            onSend={q => {
              setCitations([])
              setSelectedIndex(null)
              send(q)
            }}
          />
        </div>
        <div className="w-1/4">
          <CitationPanel
            citations={latestCitations}
            selectedIndex={selectedIndex}
            onSelect={setSelectedIndex}
          />
        </div>
      </div>
    </div>
  )
}
