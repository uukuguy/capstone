// Contract experiment. Inputs named state come from the host, not the proposal.
// A release implementation must supply authorized, reviewed public text.
export function publication(state, proposal) {
  if (!state.active || state.revision !== proposal.revision || !state.changed) return 'silent'
  if (state.independentWork && !state.actionableChoice) return 'continue'
  if (state.blocked && !state.actionableChoice) return 'limited'
  if (proposal.decision === 'ask') {
    if (!state.actionableChoice || !state.hasGrounding || state.optionCount < 2 ||
        !Number.isSafeInteger(state.optionCount) || state.optionCount > 5) return 'unresolved'
    return 'manual'
  }
  if (!['verify','continue'].includes(proposal.decision) || !state.approvedForReader ||
      typeof proposal.update !== 'string' || !proposal.update.trim() || proposal.update.length > 240)
    return 'silent'
  return 'update'
}
