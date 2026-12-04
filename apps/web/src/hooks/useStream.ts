import { useState, useCallback } from 'react'
import { streamAsk } from '../api/client'
import type { Message, Citation } from '../types'

export function useStream() {
  const [messages, setMessages] = useState<Message[]>([])
  const [isLoading, setIsLoading] = useState(false)

  const send = useCallback(async (question: string) => {
    const userMsg: Message = { id: crypto.randomUUID(), role: 'user', content: question }
    const assistantMsg: Message = { id: crypto.randomUUID(), role: 'assistant', content: '', isStreaming: true }
    setMessages(prev => [...prev, userMsg, assistantMsg])
    setIsLoading(true)

    try {
      for await (const { event, data } of streamAsk(question)) {
        if (event === 'token') {
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: m.content + (typeof data === 'string' ? data : '') }
              : m
          ))
        } else if (event === 'done') {
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: data.answer, citations: data.citations, isStreaming: false }
              : m
          ))
        } else if (event === 'error') {
          setMessages(prev => prev.map(m =>
            m.id === assistantMsg.id
              ? { ...m, content: `Error: ${data.error}`, isStreaming: false }
              : m
          ))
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

  return { messages, isLoading, send }
}
