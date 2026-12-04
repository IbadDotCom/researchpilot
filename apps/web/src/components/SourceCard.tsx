import type { Citation } from '../types'

interface Props {
  citation: Citation
  index: number
  onClick?: () => void
}

export default function SourceCard({ citation, index, onClick }: Props) {
  return (
    <div
      className="border rounded-lg p-3 bg-white cursor-pointer hover:bg-gray-50 transition-colors"
      onClick={onClick}
    >
      <div className="flex items-center gap-2 mb-1">
        <span className="text-xs font-bold bg-blue-100 text-blue-700 px-1.5 py-0.5 rounded">
          [{index}]
        </span>
        <span className="text-xs font-mono text-gray-600 truncate">
          {citation.paper_id}
        </span>
      </div>
      <div className="text-xs text-gray-700 mb-1">
        {citation.section ? `${citation.section} • ` : ''}p. {citation.page}
      </div>
      <div className="text-[11px] text-gray-500 italic">
        {citation.chunk_id ? citation.chunk_id.slice(0, 12) + '...' : 'chunk'}
      </div>
    </div>
  )
}
