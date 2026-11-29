/** The dev and preview proxy runs on this computer, so without this the backend would see every client as local. */
import { describe, expect, it, vi } from 'vitest'
import { markOtherComputer } from '../../proxy-guard'

const forwarded = (remoteAddress: string | undefined) => {
  const setHeader = vi.fn()
  markOtherComputer({ setHeader }, { socket: { remoteAddress } })
  return setHeader.mock.calls
}

describe('the proxy guard', () => {
  it.each(['127.0.0.1', '127.0.0.2', '::1', '::ffff:127.0.0.1'])('adds nothing for a browser on this computer (%s)', (address) => {
    expect(forwarded(address)).toEqual([])
  })

  it.each(['192.168.1.50', '::ffff:192.168.1.50', '10.0.0.7', '203.0.113.9', 'fe80::1', '127.0.0.1.example', ''])(
    'marks every other client, so the backend refuses it the model (%s)', (address) => {
      expect(forwarded(address)).toEqual([['x-forwarded-for', address || 'unknown']])
    })

  it('marks a client whose address is unknown', () => {
    expect(forwarded(undefined)).toEqual([['x-forwarded-for', 'unknown']])
  })
})
