import { getMeRetrieveQueryKey, useMeRetrieve } from '#/api/react-query/user-team-organization-usage'

/**
 * Whether the current user may create new projects and library items.
 *
 * It is `false` for a "Basic account", which an administrator sets in the Django admin: such a user keeps working
 * on what is shared with them, but the API refuses to create anything new, so the "New" buttons are hidden.
 *
 * While `/me` loads, or if it fails, this is `true`: hiding a button from everyone on a slow or failed request would
 * be worse than showing it to a basic account, whose request the API refuses anyway.
 */
export function useCanCreateAssets(): boolean {
  const { data: canCreateAssets } = useMeRetrieve({
    query: {
      queryKey: getMeRetrieveQueryKey(),
      // The flag rarely changes: don't refetch `/me` on every window focus just for it
      staleTime: 1000 * 60 * 5, // 5 minutes
      select: (response) => (response.status === 200 ? response.data.can_create_assets : undefined),
    },
  })

  return canCreateAssets ?? true
}
