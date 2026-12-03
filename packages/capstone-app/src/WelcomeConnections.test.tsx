import {cleanup, render, screen} from '@testing-library/react'
import {afterEach, expect, it} from 'vitest'
import type {InputCatalog} from './threadInput'
import WelcomeConnections from './WelcomeConnections'

afterEach(cleanup)

const catalog = {data_gateway: {available: true, instance_name: '本机联调'}} as InputCatalog

it('uses the admitted session catalog when navigation has no gateway projection', () => {
  render(<WelcomeConnections catalog={catalog}/>)
  expect(screen.getByText('本机联调')).toBeTruthy()
  expect(screen.getByText('可用')).toBeTruthy()
})

it('keeps a bound gateway ahead of catalog fallback even when unavailable', () => {
  render(<WelcomeConnections catalog={catalog} gateway={{available:false, instance_name:'会话已绑定网关'}}/>)
  expect(screen.getByText('会话已绑定网关')).toBeTruthy()
  expect(screen.queryByText('本机联调')).toBeNull()
})
