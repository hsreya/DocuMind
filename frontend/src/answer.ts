import { useCallback, useRef, useState } from 'react'

import * as backend from './api'
import { errorMessage } from './hooks'
import type { AnswerChecks, AnswerRequest, AnswerStatus, Citation, Passage } from './types'

export type Part = { kind: 'text'; text: string } | { kind: 'citation'; citation: Citation }

export interface Answer {
  question: string
  service: string | null
  model: string | null
  variants: string[]
  passages: Passage[]
  parts: Part[]
  state: 'searching' | 'writing' | 'stopped' | 'failed' | AnswerStatus
  error: string | null
  checks: AnswerChecks | null
  timings: Record<string, number>
}

export const isBusy = (answer: Answer | null) =>
  answer?.state === 'searching' || answer?.state === 'writing'

/**
 * The current question and its answer. It is kept above the pages, so that opening a source and
 * going back does not lose the answer or ask (and pay) for it again.
 */
export function useAnswer() {
  const [answer, setAnswer] = useState<Answer | null>(null)
  const running = useRef<AbortController | null>(null)

  const ask = useCallback(async (request: AnswerRequest) => {
    running.current?.abort()
    const controller = new AbortController()
    running.current = controller
    const change = (update: (old: Answer) => Partial<Answer>) => {
      // A stopped or replaced question must not write into the new one.
      if (!controller.signal.aborted) setAnswer((old) => old && { ...old, ...update(old) })
    }
    setAnswer({
      question: request.question,
      service: null,
      model: null,
      variants: [],
      passages: [],
      parts: [],
      state: 'searching',
      error: null,
      checks: null,
      timings: {},
    })
    let finished = false
    try {
      for await (const event of backend.ask(request, controller.signal)) {
        if (event.type === 'sources') {
          const { service, model, variants, passages } = event
          change(() => ({ service, model, variants, passages, state: 'writing' }))
        } else if (event.type === 'text') {
          change(({ parts }) => ({ parts: [...parts, { kind: 'text', text: event.text }] }))
        } else if (event.type === 'citation') {
          change(({ parts }) => ({ parts: [...parts, { kind: 'citation', citation: event }] }))
        } else if (event.type === 'done') {
          finished = true
          change(() => ({ state: event.status, checks: event.checks, timings: event.timings_ms }))
        } else {
          finished = true
          change(() => ({ state: 'failed', error: event.message }))
        }
      }
      if (!finished)
        change(() => ({ state: 'failed', error: 'The answer ended too early. Please try again.' }))
    } catch (reason) {
      change(() => ({ state: 'failed', error: errorMessage(reason) }))
    }
  }, [])

  const stop = useCallback(() => {
    running.current?.abort()
    setAnswer((old) => old && { ...old, state: 'stopped' })
  }, [])

  return { answer, ask, stop }
}
