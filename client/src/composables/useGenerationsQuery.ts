import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'

import { Configuration, GenerationsApi, ResponseError, type GenerationCreate } from '@/services'

const api = new GenerationsApi(new Configuration({ basePath: '' }))

const generationStatusKey = (id: string) => ['generations', 'status', id] as const

const isNotFound = (error: unknown) =>
  error instanceof ResponseError && error.response.status === 404

export const useGenerationsQuery = ({
  active = false,
  preview,
}: {
  active?: Readonly<Ref<boolean>> | boolean
  preview?: {
    generationId: Readonly<Ref<string>>
    active: Readonly<Ref<boolean>>
  }
} = {}) => {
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

  const {
    data: generationPreview,
    isFetching: isGenerationPreviewFetching,
    isError: isGenerationPreviewError,
    refetch: loadGenerationPreview,
  } = useQuery({
    queryKey: computed(() => ['generations', 'preview', preview?.generationId.value ?? '']),
    queryFn: ({ queryKey: [, , id], signal }) =>
      api.getGenerationPreview({ id: id! }, { signal, cache: 'no-store' }),
    enabled: computed(() => Boolean(preview?.active.value && preview.generationId.value)),
    staleTime: Infinity,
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

  const isGenerationError = computed(() =>
    ['submitFailed', 'failed', 'notFound', 'statusUnavailable'].includes(generationStatus.value),
  )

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

  const {
    mutateAsync: mutateGenerationExport,
    isPending: isGenerationExportPending,
    isError: isGenerationExportError,
    error: generationExportError,
    variables: generationExportVariables,
  } = useMutation({
    mutationFn: async ({ generationId, name }: { generationId: string; name: string }) => {
      let blob: Blob

      try {
        blob = await api.exportGeneration(
          { id: generationId },
          { signal: controller.signal, cache: 'no-store' },
        )
      } catch (error) {
        if (error instanceof ResponseError) {
          const body: unknown = await error.response.json().catch(() => null)

          if (
            typeof body === 'object' &&
            body !== null &&
            'detail' in body &&
            typeof body.detail === 'string'
          ) {
            throw new Error(body.detail)
          }
        }

        throw error
      }

      if (controller.signal.aborted) return

      const url = URL.createObjectURL(blob)

      const link = document.createElement('a')

      link.href = url
      link.download = `${name}.zip`
      document.body.append(link)

      try {
        link.click()
      } finally {
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    },
  })

  const exportGeneration = async (generationId: string, name: string) => {
    if (!generationId || isGenerationExportPending.value || controller.signal.aborted) return

    await mutateGenerationExport({ generationId, name }).catch(() => undefined)
  }

  onScopeDispose(() => controller.abort())

  return {
    generations: computed(() => generations.value ?? []),
    isGenerationsFetching,
    isGenerationsError,
    loadGenerations,
    generationPreview,
    isGenerationPreviewFetching,
    isGenerationPreviewError,
    loadGenerationPreview,
    generation: data,
    generationStatus,
    generationFailureReason: computed(() => data.value?.failureReason ?? ''),
    isGenerationPending: isPending,
    isGenerationBusy,
    isGenerationError,
    createGeneration,
    exportGeneration,
    isGenerationExportPending,
    isGenerationExportError,
    generationExportError,
    generationExportId: computed(() => generationExportVariables.value?.generationId),
  }
}
