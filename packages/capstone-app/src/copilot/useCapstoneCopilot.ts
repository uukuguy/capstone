import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {randomUuid} from '../commandKey'
import { CapstoneCopilotClient } from './copilotClient'
import type {
  CapstoneActionProposal,
  CapstoneAppContext,
  CapstoneCopilotClientConfig,
  CopilotMessage,
  CopilotEventDetail,
  CopilotHostListener,
  VerifiedGatewayCallTrace,
} from './types'

export interface UseCapstoneCopilotOptions {
  onHostEvent?: CopilotHostListener
  threadId: string | null
  clientConfig?: CapstoneCopilotClientConfig
  appContext?: CapstoneAppContext | null
  workMode?: 'standard' | 'aligned' | 'answer_only'
  onApplyProposal?: (proposal: CapstoneActionProposal, operationId: string) => void | Promise<void>
  onDismissProposal?: (proposal: CapstoneActionProposal) => void | Promise<void>
}

export function useCapstoneCopilot(options: UseCapstoneCopilotOptions) {
  const {
    threadId,
    clientConfig,
    appContext = null,
    workMode = 'aligned',
    onApplyProposal,
    onDismissProposal,
  } = options

  const client = useMemo(
    () => new CapstoneCopilotClient(clientConfig),
    [clientConfig?.apiBaseUrl, clientConfig?.workTargetId, clientConfig?.fetchImpl, clientConfig?.headers, clientConfig?.workspace, clientConfig?.authMode],
  )

  const [messages, setMessages] = useState<CopilotMessage[]>([])
  const [proposals, setProposals] = useState<CapstoneActionProposal[]>([])
  const [verifiedGatewayCalls, setVerifiedGatewayCalls] = useState<VerifiedGatewayCallTrace[]>([])
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const epochRef = useRef(0)
  const streamAbortRef = useRef<AbortController | null>(null)
  const resolvingRef = useRef(new Set<string>())
  const listener = useRef(options.onHostEvent)
  useEffect(() => { listener.current = options.onHostEvent }, [options.onHostEvent])
  const workTargetId = clientConfig?.workTargetId
  const notify = useCallback((detail: CopilotEventDetail) => {
    if (!threadId || !listener.current) return
    // Host observers cannot veto a command or interrupt an accepted stream.
    const reportFailure = () => console.warn('Copilot host notification failed', detail.type)
    try {
      void Promise.resolve(listener.current({
        schema: 'capstone-copilot-event/1', threadId, workTargetId, ...detail,
      })).catch(reportFailure)
    } catch {
      reportFailure()
    }
  }, [threadId, workTargetId])

  const refreshThreadState = useCallback(async () => {
    if (!threadId) {
      return
    }
    const currentEpoch = epochRef.current
    try {
      const results = await Promise.allSettled([
        client.fetchProposals(threadId).then(page => {
          if (epochRef.current === currentEpoch) setProposals(page.items)
        }),
        (async () => {
          // The selector needs one entry per attempt. Load full arguments only
          // for the selected attempt, even on Threads with many search calls.
          const entries = new Map<string, VerifiedGatewayCallTrace>()
          const cursors = new Set<string>()
          let cursor: string | undefined
          do {
            const page = await client.fetchGatewayCalls(threadId, {cursor})
            if (epochRef.current !== currentEpoch) return
            for (const call of page.items) {
              if (call.attempt_id && !entries.has(call.attempt_id)) entries.set(call.attempt_id, call)
            }
            if (!page.has_more) break
            if (!page.next_cursor || cursors.has(page.next_cursor)) throw new Error('Invalid trace cursor')
            cursor = page.next_cursor
            cursors.add(cursor)
          } while (cursor)
          setVerifiedGatewayCalls([...entries.values()])
        })(),
      ])
      const failure = results.find(result => result.status === 'rejected')
      if (failure) throw failure.reason
    } catch (cause) {
      if (epochRef.current === currentEpoch) setError(cause instanceof Error ? cause.message : String(cause))
    }
  }, [client, threadId])

  useEffect(() => {
    epochRef.current += 1
    streamAbortRef.current?.abort()
    streamAbortRef.current = null
    setMessages([])
    setProposals([])
    setVerifiedGatewayCalls([])
    setStreaming(false)
    setError(null)

    if (!threadId) {
      return
    }
    void refreshThreadState()
    const historyController = new AbortController()
    const historyEpoch = epochRef.current
    void client.readConversation(threadId, historyController.signal).then(async history => {
      if (epochRef.current !== historyEpoch || historyController.signal.aborted) return
      setMessages(current => current.length ? current : history.messages)
      notify({type:'history_loaded', messageCount:history.messages.length})
      if (!history.attemptId || streamAbortRef.current) return
      const attemptId = history.attemptId
      const answerId = `answer_${attemptId}`
      streamAbortRef.current = historyController
      setStreaming(true)
      notify({type:'resumed', messageId:answerId, attemptId})
      try {
        const result = await client.followAttempt(threadId, history.cursor, attemptId, {
          signal: historyController.signal,
          onDelta: delta => {
            if (epochRef.current === historyEpoch) setMessages(current =>
              current.map(message => message.id === answerId ? {...message, content:message.content + delta} : message))
          },
        }, undefined, history.runId)
        if (epochRef.current !== historyEpoch) return
        if (historyController.signal.aborted) throw new DOMException('Aborted', 'AbortError')
        notify({type:'completed', messageId:answerId, attemptId})
        setMessages(current => current.map(message => message.id === answerId
          ? {...message, content:typeof result.answer === 'string' ? result.answer : message.content, status:'done'} : message))
        await refreshThreadState()
      } catch (error) {
        if (epochRef.current !== historyEpoch) return
        if (historyController.signal.aborted) {
          notify({type:'detached', messageId:answerId})
          setMessages(current => current.map(item => item.id === answerId ? {...item, status:'aborted'} : item))
          return
        }
        notify({type:'failed', messageId:answerId})
        const message = error instanceof Error ? error.message : String(error)
        setError(message)
        setMessages(current => current.map(item => item.id === answerId ? {...item, status:'error', errorMessage:message} : item))
      } finally {
        if (streamAbortRef.current === historyController) {
          streamAbortRef.current = null
          if (epochRef.current === historyEpoch) setStreaming(false)
        }
      }
    }).catch(error => {
      if (!historyController.signal.aborted && epochRef.current === historyEpoch) {
        notify({type:'history_failed'})
        setError(error instanceof Error ? error.message : String(error))
      }
    })

    return () => {
      historyController.abort()
      epochRef.current += 1
      streamAbortRef.current?.abort()
      streamAbortRef.current = null
    }
  }, [threadId, refreshThreadState, client, notify])

  const sendMessage = useCallback(
    async (prompt: string, overrideWorkMode?: 'standard' | 'aligned' | 'answer_only', submittedContext = appContext) => {
      const trimmed = prompt.trim()
      if (!threadId || !trimmed) {
        return
      }
      if (streamAbortRef.current) return
      const controller = new AbortController()
      streamAbortRef.current = controller
      const currentEpoch = epochRef.current

      const turnId = randomUuid()
      const userId = `u_${turnId}`
      const assistantId = `a_${turnId}`
      notify({type:'sending', messageId:assistantId})
      setMessages((prev) => [
        ...prev,
        { id: userId, role: 'user', content: trimmed, status: 'done' },
        { id: assistantId, role: 'assistant', content: '', status: 'streaming',
          offeredActions: Array.isArray(submittedContext?.data.actions)
            ? submittedContext.data.actions.flatMap(item=>typeof item?.token==='string'?[item.token]:[]) : [] },
      ])
      setStreaming(true)
      setError(null)

      try {
        const result = await client.sendTurn(threadId, trimmed, {
          workMode: overrideWorkMode ?? workMode,
          appContext: submittedContext,
          signal: controller.signal,
          onAccepted: (commandId, attemptId) => {
            if (epochRef.current === currentEpoch && !controller.signal.aborted)
              notify({type:'accepted', messageId:assistantId, commandId, attemptId})
          },
          onDelta: (delta) => {
            if (epochRef.current !== currentEpoch) {
              return
            }
            setMessages((prev) =>
              prev.map((msg) => (msg.id === assistantId ? { ...msg, content: msg.content + delta } : msg)),
            )
          },
          onEvent: (evt) => {
            if (epochRef.current !== currentEpoch) {
              return
            }
            const inlineProposal = evt.action_proposal as CapstoneActionProposal | undefined
            if (inlineProposal && typeof inlineProposal.proposal_id === 'string') {
              setMessages((prev) =>
                prev.map((msg) => (msg.id === assistantId ? { ...msg, proposal: inlineProposal } : msg)),
              )
              setProposals((prev) =>
                prev.some((p) => p.proposal_id === inlineProposal.proposal_id)
                  ? prev
                  : [...prev, { ...inlineProposal, status: inlineProposal.status ?? 'pending' }],
              )
            }
          },
        })

        if (epochRef.current !== currentEpoch) {
          return
        }
        if (controller.signal.aborted) throw new DOMException('Aborted', 'AbortError')
        notify({type:'completed', messageId:assistantId, attemptId:result.attempt_id})
        const finalText = typeof result.answer === 'string' ? result.answer : undefined
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantId
              ? {
                  ...msg,
                  content: finalText || msg.content || '',
                  status: 'done',
                }
              : msg,
          ),
        )
        void refreshThreadState()
      } catch (err) {
        if (epochRef.current !== currentEpoch) {
          return
        }
        const aborted = controller.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')
        notify({type:aborted ? 'detached' : 'failed', messageId:assistantId})
        const messageText = err instanceof Error ? err.message : String(err)
        if (!aborted) {
          setError(messageText)
        }
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantId
              ? { ...msg, status: aborted ? 'aborted' : 'error', ...(aborted ? {} : { errorMessage: messageText }) }
              : msg,
          ),
        )
      } finally {
        if (streamAbortRef.current === controller) {
          streamAbortRef.current = null
          setStreaming(false)
        }
      }
    },
    [threadId, client, workMode, appContext, refreshThreadState, notify],
  )

  const handleResolveProposal = useCallback(
    async (proposal: CapstoneActionProposal, status: 'applied' | 'dismissed', note?: string) => {
      if (!threadId) {
        return
      }
      const currentEpoch = epochRef.current
      const key = `${currentEpoch}:${proposal.proposal_id}`
      if (resolvingRef.current.has(key)) return
      resolvingRef.current.add(key)
      let updated: CapstoneActionProposal
      try {
        if (status === 'applied') {
          if (!onApplyProposal) throw new Error('No proposal handler is available')
          const reserved = await client.resolveProposal(threadId, proposal.proposal_id, 'applying', note)
          if (epochRef.current !== currentEpoch) return
          if (reserved.proposal_id !== proposal.proposal_id)
            throw new Error('Proposal reservation mismatch')
          if (reserved.status === 'applied') {
            updated = reserved
          } else {
            if (reserved.status !== 'applying') throw new Error('Proposal reservation mismatch')
            setProposals((prev) => prev.map((item) => item.proposal_id === proposal.proposal_id ? reserved : item))
            await onApplyProposal(reserved, `${threadId}:${proposal.proposal_id}`)
            updated = await client.resolveProposal(threadId, proposal.proposal_id, status, note)
          }
        } else {
          updated = await client.resolveProposal(threadId, proposal.proposal_id, status, note)
          if (onDismissProposal && epochRef.current === currentEpoch) await onDismissProposal(updated)
        }
      } catch (error) {
        if (epochRef.current === currentEpoch) setError(error instanceof Error ? error.message : String(error))
        return
      } finally {
        resolvingRef.current.delete(key)
      }
      if (epochRef.current !== currentEpoch) return
      setProposals((prev) =>
        prev.map((item) => (item.proposal_id === proposal.proposal_id ? updated : item)),
      )
      setMessages((prev) =>
        prev.map((msg) =>
          msg.proposal?.proposal_id === proposal.proposal_id ? { ...msg, proposal: updated } : msg,
        ),
      )
    },
    [threadId, client, onApplyProposal, onDismissProposal],
  )

  return {
    messages,
    proposals,
    verifiedGatewayCalls,
    streaming,
    error,
    sendMessage,
    abort: () => streamAbortRef.current?.abort(),
    refreshThreadState,
    loadAttemptCalls: async (attemptId: string) => {
      if (!threadId || !attemptId) throw new Error('Select an attempt')
      const seen = new Set<string>()
      const cursors = new Set<string>()
      const calls: VerifiedGatewayCallTrace[] = []
      let cursor: string | undefined
      let through: number | undefined
      for (;;) {
        const page = await client.fetchGatewayCalls(threadId, { attemptId, cursor })
        if (!Number.isSafeInteger(page.through_event_seq) || (through !== undefined && page.through_event_seq !== through))
          throw new Error('Call trace snapshot changed')
        through = page.through_event_seq
        for (const call of page.items) {
          if (call.attempt_id !== attemptId || !call.read_only_verified || call.status !== 'ok' || call.arguments_truncated)
            throw new Error('Call trace cannot be solidified')
          if (!seen.has(call.tool_call_id)) { seen.add(call.tool_call_id); calls.push(call) }
        }
        if (page.has_more === false) {
          if (page.complete !== true || page.limitations?.length) throw new Error('Call trace is incomplete')
          return calls
        }
        if (page.has_more !== true) throw new Error('Call trace completeness is unknown')
        if (!page.next_cursor || cursors.has(page.next_cursor)) throw new Error('Call trace cursor is invalid')
        cursors.add(page.next_cursor)
        cursor = page.next_cursor
      }
    },
    applyProposal: (proposal: CapstoneActionProposal, note?: string) =>
      handleResolveProposal(proposal, 'applied', note),
    dismissProposal: (proposal: CapstoneActionProposal, note?: string) =>
      handleResolveProposal(proposal, 'dismissed', note),
  }
}
