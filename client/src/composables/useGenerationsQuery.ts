import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'

import { Configuration, GenerationsApi, ResponseError, type GenerationCreate } from '@/services'

const api = new GenerationsApi(new Configuration({ basePath: '' }))

const generationStatusKey = (id: string) => ['generations', 'status', id] as const

const isNotFound = (error: unknown) =>
  error instanceof ResponseError && error.response.status === 404

export const useGenerationsQuery = (active: Readonly<Ref<boolean>> | boolean = false) => {
  const client = useQueryClient()

  const {
    data: generations,
    isFetching: isGenerationsFetching,
    isError: isGenerationsError,
    refetch: loadGenerations,
  } = useQuery({
    queryKey: ['generations', 'list'],
    queryFn: ({ signal }) => api.listGenerations({ signal, cache: 'no-store' }),
    enabled: active,
  })

  const generationId = ref('')

  const controller = new AbortController()

  const { mutateAsync, isPending, isError } = useMutation({
    mutationFn: async (input: GenerationCreate) => {
      const accepted = await api.createGeneration(
        { generationCreate: input },
        { signal: controller.signal },
      )
      if (controller.signal.aborted) return

      client.setQueryData(generationStatusKey(accepted.id), accepted)
      generationId.value = accepted.id
    },
  })

  const { data, error } = useQuery({
    queryKey: computed(() => generationStatusKey(generationId.value)),
    queryFn: ({ queryKey: [, , id], signal }) =>
      api.getGenerationStatus({ id }, { signal, cache: 'no-store' }),
    enabled: computed(() => Boolean(generationId.value)),
    staleTime: Infinity,
    refetchInterval: ({ state }) =>
      ['queued', 'generating'].includes(state.data?.status ?? '') && !isNotFound(state.error)
        ? 10_000
        : false,
    refetchIntervalInBackground: true,
  })

  watch(
    () => data.value?.status,
    (status) => {
      if (status === 'succeeded')
        void client.invalidateQueries({ queryKey: ['generations', 'list'] })
    },
  )

  const generationStatus = computed(() => {
    if (isPending.value) return 'submitting'
    if (isError.value) return 'submitFailed'
    if (!generationId.value) return 'idle'
    if (error.value) return isNotFound(error.value) ? 'notFound' : 'statusUnavailable'

    return data.value?.status ?? 'queued'
  })

  const isGenerationBusy = computed(
    () =>
      isPending.value ||
      ['queued', 'generating', 'statusUnavailable'].includes(generationStatus.value),
  )

  const createGeneration = async (input: GenerationCreate) => {
    if (isGenerationBusy.value || controller.signal.aborted) return

    generationId.value = ''
    await mutateAsync(input).catch(() => undefined)
  }

  onScopeDispose(() => controller.abort())

  return {
    generations: computed(() => generations.value ?? []),
    isGenerationsFetching,
    isGenerationsError,
    loadGenerations,
    generation: data,
    generationStatus,
    generationFailureReason: computed(() => data.value?.failureReason ?? ''),
    isGenerationPending: isPending,
    isGenerationBusy,
    createGeneration,
  }
}
