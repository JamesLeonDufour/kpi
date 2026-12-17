import { renderHook } from '@testing-library/react'
import { useCanCreateAssets } from './useCanCreateAssets'

// What `/me` answers: a response, or `undefined` while it loads. The `select` passed in is applied the way React
// Query would.
let mockMeResponse: { status: number; data: { can_create_assets?: boolean } } | undefined

jest.mock('#/api/react-query/user-team-organization-usage', () => {
  return {
    getMeRetrieveQueryKey: () => ['/api/v2/me/'],
    useMeRetrieve: (options: { query: { select: Function } }) => {
      return {
        data: mockMeResponse === undefined ? undefined : options.query.select(mockMeResponse),
      }
    },
  }
})

function renderCanCreateAssets(response: typeof mockMeResponse) {
  mockMeResponse = response
  return renderHook(() => useCanCreateAssets()).result.current
}

describe('useCanCreateAssets', () => {
  it('is true for a regular account', () => {
    chai.expect(renderCanCreateAssets({ status: 200, data: { can_create_assets: true } })).to.equal(true)
  })

  it('is false for a basic account', () => {
    chai.expect(renderCanCreateAssets({ status: 200, data: { can_create_assets: false } })).to.equal(false)
  })

  it('is true while /me loads', () => {
    chai.expect(renderCanCreateAssets(undefined)).to.equal(true)
  })

  it('is true when /me fails', () => {
    chai.expect(renderCanCreateAssets({ status: 401, data: {} })).to.equal(true)
  })
})
