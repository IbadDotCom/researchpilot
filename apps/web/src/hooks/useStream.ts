import { useState, useCallback } from 'react'
import { streamAsk } from '../api/client'
import type { Message, Citation } from '../types'

interface StreamEvent {
  event: string
  data: any
}

export function useStream() {
  const [messages, setMessages] = useState<Message[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [citations, setCitations] = useState<Citation[]>([])
  const [cacheHit, setCacheHit] = useState<boolean>(false)
  const [similarity, setSimilarity] = useState<number>(0)

  const send = useCallback(async (question: string) => {
    const userMsg: Message = { id: crypto.randomUUID(), role: 'user', content: question }
    const assistantMsg: Message = { id: crypto.randomUUID(), role: 'assistant', content: '', isStreaming: true }
    setMessages(prev => [...prev, userMsg, assistantMsg])
    setIsLoading(true)
    setCitations([])
    setCacheHit(false)
    setSimilarity(0)

    try {
      for await (const event of streamAsk(question)) {
        if (event.event === 'token') {
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: m.content + (typeof event.data === 'string' ? event.data : '') }
              : m
          ))
        } else if (event.event === 'done') {
          const data = event.data
          setCacheHit(!!data.cache_hit)
          setSimilarity(data.similarity ?? 0)
          const cits: Citation[] = data.citations ?? []
          setCitations(cits)
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: data.answer, citations: cits, isStreaming: false }
              : m
          ))
        } else if (event.event === 'error') {
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: `Error: ${event.data.error}`, isStreaming: false }
              : m
          ))
        } else if (event.event === 'status') {
          // Optional: show stage in UI (retrieving, generating, cache_hit)
          console.log('status:', event.data)
        }
      }
    } catch (err) {
      setMessages(prev => prev.map(m =>
        m.id === assistantMsg.id
          ? { ...m, content: `Error: ${err}`, isStreaming: false }
          : m
      ))
    } finally {
      setIsLoading(false)
    }
  }, [])

  return { messages, isLoading, citations, cacheHit, similarity, send }
}

