import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { CapstoneCopilotClient } from './copilotClient'
import type {
  CapstoneActionProposal,
  CapstoneAppContext,
  CapstoneCopilotClientConfig,
  CopilotMessage,
  VerifiedGatewayCallTrace,
} from './types'

export interface UseCapstoneCopilotOptions {
  threadId: string | null
  clientConfig?: CapstoneCopilotClientConfig
  appContext?: CapstoneAppContext | null
  workMode?: 'standard' | 'aligned'
  onApplyProposal?: (proposal: CapstoneActionProposal) => void | Promise<void>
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
    [clientConfig?.apiBaseUrl, clientConfig?.workTargetId, clientConfig?.fetchImpl, clientConfig?.headers],
  )

  const [messages, setMessages] = useState<CopilotMessage[]>([])
  const [proposals, setProposals] = useState<CapstoneActionProposal[]>([])
  const [verifiedGatewayCalls, setVerifiedGatewayCalls] = useState<VerifiedGatewayCallTrace[]>([])
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const epochRef = useRef(0)
  const streamAbortRef = useRef<AbortController | null>(null)

  const refreshThreadState = useCallback(async () => {
    if (!threadId) {
      return
    }
    const currentEpoch = epochRef.current
    try {
      const [proposalsRes, callsRes] = await Promise.all([
        client.fetchProposals(threadId).catch(() => ({ items: [] as CapstoneActionProposal[] })),
        client.fetchGatewayCalls(threadId, { readonlyOnly: true, status: 'ok' }).catch(() => ({
          items: [] as VerifiedGatewayCallTrace[],
        })),
      ])
      if (epochRef.current !== currentEpoch) {
        return
      }
      setProposals(proposalsRes.items ?? [])
      setVerifiedGatewayCalls(callsRes.items ?? [])
    } catch {
      // Keep non-fatal refresh errors silent unless directly triggered by sendMessage.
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

    return () => {
      epochRef.current += 1
      streamAbortRef.current?.abort()
      streamAbortRef.current = null
    }
  }, [threadId, refreshThreadState])

  const sendMessage = useCallback(
    async (prompt: string, overrideWorkMode?: 'standard' | 'aligned') => {
      const trimmed = prompt.trim()
      if (!threadId || !trimmed) {
        return
      }
      streamAbortRef.current?.abort()
      const controller = new AbortController()
      streamAbortRef.current = controller
      const currentEpoch = epochRef.current

      const userId = `u_${Date.now().toString(36)}`
      const assistantId = `a_${Date.now().toString(36)}`
      setMessages((prev) => [
        ...prev,
        { id: userId, role: 'user', content: trimmed, status: 'done' },
        { id: assistantId, role: 'assistant', content: '', status: 'streaming' },
      ])
      setStreaming(true)
      setError(null)

      try {
        const result = await client.sendTurn(threadId, trimmed, {
          workMode: overrideWorkMode ?? workMode,
          appContext,
          signal: controller.signal,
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
        const finalText = typeof result.answer === 'string' ? result.answer : undefined
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantId
              ? {
                  ...msg,
                  content: msg.content || finalText || '',
                  status: 'done',
                }
              : msg,
          ),
        )
        setStreaming(false)
        await refreshThreadState()
      } catch (err) {
        if (epochRef.current !== currentEpoch) {
          return
        }
        const aborted = err instanceof DOMException && err.name === 'AbortError'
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
        setStreaming(false)
      }
    },
    [threadId, client, workMode, appContext, refreshThreadState],
  )

  const handleResolveProposal = useCallback(
    async (proposal: CapstoneActionProposal, status: 'applied' | 'dismissed', note?: string) => {
      if (!threadId) {
        return
      }
      if (status === 'applied' && onApplyProposal) {
        await onApplyProposal(proposal)
      } else if (status === 'dismissed' && onDismissProposal) {
        await onDismissProposal(proposal)
      }
      const updated = await client.resolveProposal(threadId, proposal.proposal_id, status, note)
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
    applyProposal: (proposal: CapstoneActionProposal, note?: string) =>
      handleResolveProposal(proposal, 'applied', note),
    dismissProposal: (proposal: CapstoneActionProposal, note?: string) =>
      handleResolveProposal(proposal, 'dismissed', note),
  }
}
