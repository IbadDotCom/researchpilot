import { useState } from 'react'
import { useStream } from './hooks/useStream'
import ChatWindow from './components/ChatWindow'
import CitationPanel from './components/CitationPanel'
import EvalDashboard from './components/EvalDashboard'

export default function App() {
  const { messages, isLoading, citations, cacheHit, similarity, send } = useStream()
  const [view, setView] = useState<'chat' | 'eval'>('chat')
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null)

  return (
    <div className="h-screen flex flex-col">
      <header className="bg-white shadow px-4 py-3 flex items-center gap-4">
        <div className="flex items-center gap-2">
          <h1 className="text-xl font-bold">ResearchPilot</h1>
          <span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded">
            Dev
          </span>
        </div>
        <nav className="ml-auto flex gap-4">
          <button
            onClick={() => setView('chat')}
            className={`px-3 py-1 rounded text-sm font-medium ${
              view === 'chat'
                ? 'bg-blue-100 text-blue-700'
                : 'text-gray-600 hover:bg-gray-100'
            }`}
          >
            Chat
          </button>
          <button
            onClick={() => setView('eval')}
            className={`px-3 py-1 rounded text-sm font-medium ${
              view === 'eval'
                ? 'bg-blue-100 text-blue-700'
                : 'text-gray-600 hover:bg-gray-100'
            }`}
          >
            Evaluation
          </button>
        </nav>
      </header>
      <div className="flex-1 flex overflow-hidden">
        {view === 'chat' ? (
          <div className="w-3/4 border-r border-gray-200 flex flex-col">
            <ChatWindow
              messages={messages}
              isLoading={isLoading}
              citations={citations}
              selectedIndex={selectedIndex}
              onSelect={setSelectedIndex}
              onSend={send}
              cacheHit={cacheHit}
              similarity={similarity}
            />
          </div>
        ) : (
          <EvalDashboard />
        )}
        {view === 'chat' && (
          <div className="w-1/4">
            <CitationPanel
              citations={citations}
              selectedIndex={selectedIndex}
              onSelect={setSelectedIndex}
            />
          </div>
        )}
      </div>
    </div>
  )
}
