import type { Citation } from '../types'
import SourceCard from './SourceCard'

interface Props {
  citations: Citation[]
  selectedIndex: number | null
  onSelect: (index: number) => void
}

export default function CitationPanel({ citations, selectedIndex, onSelect }: Props) {
  if (citations.length === 0) {
    return (
      <div className="border-l border-gray-200 bg-gray-50 p-4">
        <h3 className="text-sm font-semibold text-gray-700 mb-2">Citations</h3>
        <p className="text-sm text-gray-500 italic">
          No citations yet. Ask a question to see sources.
        </p>
      </div>
    )
  }

  return (
    <div className="border-l border-gray-200 bg-gray-50 p-4 flex flex-col">
      <h3 className="text-sm font-semibold text-gray-700 mb-3">
        Citations ({citations.length})
      </h3>
      <div className="overflow-y-auto flex-1 space-y-2">
        {citations.map((citation, i) => (
          <SourceCard
            key={i}
            citation={citation}
            index={i + 1}
            onClick={() => onSelect(i)}
            className={
              selectedIndex === i
                ? 'bg-blue-50 border-blue-200'
                : 'border-gray-200'
            }
          />
        ))}
      </div>
    </div>
  )
}
