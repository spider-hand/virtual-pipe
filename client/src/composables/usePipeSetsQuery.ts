import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'

import { Configuration, PipesetsApi } from '@/services'

const api = new PipesetsApi(new Configuration({ basePath: '' }))

const pipeSetsKey = ['pipeSets'] as const
const pipeSetsListKey = [...pipeSetsKey, 'list'] as const

export const usePipeSetsQuery = () => {
  const client = useQueryClient()

  const { data, isFetching, isError, refetch } = useQuery({
    queryKey: pipeSetsListKey,
    queryFn: ({ signal }) => api.listPipeSets({ signal, cache: 'no-store' }),
    enabled: false,
  })

  const load = async () => {
    if (isFetching.value) void client.cancelQueries({ queryKey: pipeSetsListKey })

    const result = await refetch()
    if (result.isSuccess) return result.data
  }

  return {
    pipeSets: computed(() => data.value ?? []),
    isPipeSetsFetching: isFetching,
    isPipeSetsError: isError,
    loadPipeSets: load,
  }
}
