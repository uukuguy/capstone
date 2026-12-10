import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { CapstoneCopilotPanel } from './CapstoneCopilotPanel'
import type { CapstoneActionProposal, VerifiedGatewayCallTrace } from './types'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const PENDING_PROPOSAL: CapstoneActionProposal = {
  schema: 'capstone-action-proposal/1',
  proposal_id: 'prop_abcd1234',
  action_type: 'update_draft_scope',
  title: 'Apply draft scope for station S1',
  summary: 'Date range 2026-07-01..2026-07-31',
  payload: { station_ids: ['S1'], date_start: '2026-07-01', date_end: '2026-07-31' },
  provenance_refs: ['call_1'],
  requires_confirmation: true,
  status: 'pending',
}

const VERIFIED_TRACE: VerifiedGatewayCallTrace = {
  tool_call_id: 'call_ro_1',
  registered_tool_name: 'gw_query',
  tool_name: 'query_table',
  read_only_verified: true,
  status: 'ok',
  reused: false,
  connection_id: 'conn-1',
  instance_id: 'inst-1',
  catalog_revision: 'cat-1',
  tool_contract_revision: 'rev-1',
  arguments: { table: 'GEN_TABLE' },
  arguments_sha256: 'a'.repeat(64),
  output_sha256: 'b'.repeat(64),
  observed_at: '2026-12-10T00:00:00Z',
}

describe('CapstoneCopilotPanel', () => {
  it('submits app_context + work_mode, resolves proposals, and triggers distill callback', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/proposals')) {
        return new Response(JSON.stringify({ items: [PENDING_PROPOSAL] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.includes('/gateway-calls')) {
        return new Response(JSON.stringify({ items: [VERIFIED_TRACE] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (url.endsWith('/proposals/prop_abcd1234/resolve')) {
        return new Response(
          JSON.stringify({ proposal: { ...PENDING_PROPOSAL, status: 'applied' } }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (url.endsWith('/work')) {
        const sent = JSON.parse(String(init?.body))
        expect(sent.payload.work_mode).toBe('aligned')
        expect(sent.payload.app_context.source).toBe('host-workbench')
        expect(sent.payload.app_context.data.active_id).toBe('case-1')
        return new Response(JSON.stringify({ answer: 'Checked station S1 safely.' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response('{}', { status: 404 })
    })

    const onApplyProposal = vi.fn()
    const onDistill = vi.fn()

    render(
      <CapstoneCopilotPanel
        threadId="thr_case_1"
        clientConfig={{ apiBaseUrl: 'http://host.local', fetchImpl: fetchMock as unknown as typeof fetch }}
        appContext={{ source: 'host-workbench', summary: 'Case 1 active', data: { active_id: 'case-1' } }}
        workMode="aligned"
        onApplyProposal={onApplyProposal}
        onDistill={onDistill}
      />,
    )

    await waitFor(() => {
      expect(screen.getByText('Apply draft scope for station S1')).toBeTruthy()
      expect(screen.getByText('Solidify Verified Calls')).toBeTruthy()
    })

    fireEvent.click(screen.getByText('Solidify Verified Calls'))
    expect(onDistill).toHaveBeenCalledWith([VERIFIED_TRACE])

    fireEvent.click(screen.getByText('Apply'))
    await waitFor(() => {
      expect(onApplyProposal).toHaveBeenCalledWith(PENDING_PROPOSAL)
      expect(screen.queryByText('Apply draft scope for station S1')).toBeNull()
    })

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Check missing log' } })
    fireEvent.click(screen.getByText('Send'))
    await waitFor(() => {
      expect(screen.getByText('Checked station S1 safely.')).toBeTruthy()
    })
  })

  it('aborts in-flight stream and clears stale state immediately on threadId switch', async () => {
    let capturedSignal: AbortSignal | undefined
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.includes('/work') && url.includes('thr_a')) {
        capturedSignal = init?.signal ?? undefined
        return await new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => {
            reject(new DOMException('Aborted', 'AbortError'))
          })
        })
      }
      if (url.includes('/proposals') || url.includes('/gateway-calls')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response('{}', { status: 404 })
    })

    function Harness() {
      const [tid, setTid] = useState('thr_a')
      return (
        <div>
          <button type="button" onClick={() => setTid('thr_b')}>
            SwitchToB
          </button>
          <CapstoneCopilotPanel
            threadId={tid}
            clientConfig={{ apiBaseUrl: 'http://host.local', fetchImpl: fetchMock as unknown as typeof fetch }}
          />
        </div>
      )
    }

    render(<Harness />)

    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Prompt for Case A' } })
    fireEvent.click(screen.getByText('Send'))
    await waitFor(() => {
      expect(capturedSignal).toBeDefined()
      expect(screen.getByText('Prompt for Case A')).toBeTruthy()
    })

    fireEvent.click(screen.getByText('SwitchToB'))
    expect(capturedSignal?.aborted).toBe(true)
    await waitFor(() => {
      expect(screen.queryByText('Prompt for Case A')).toBeNull()
    })
  })
})
