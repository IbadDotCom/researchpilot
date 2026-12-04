import { useStream } from './hooks/useStream'
import ChatWindow from './components/ChatWindow'

export default function App() {
  const { messages, isLoading, send } = useStream()
  return (
    <div className="h-screen flex flex-col">
      <header className="bg-white shadow px-4 py-3">
        <h1 className="text-xl font-bold">ResearchPilot</h1>
        <p className="text-sm text-gray-500">Ask questions over arXiv papers</p>
      </header>
      <div className="flex-1 overflow-hidden">
        <ChatWindow messages={messages} isLoading={isLoading} onSend={send} />
      </div>
    </div>
  )
}
