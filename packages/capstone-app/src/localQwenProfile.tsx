export function isLocalQwenProfile(profile?: {id:string;icon?:string}) {
  return profile?.icon === 'qwen' || profile?.id === 'local-qwen4-35b-a3b'
}

export function LocalQwenIcon() {
  return <img src="/icons/qwen.svg" alt="" aria-hidden="true"/>
}
