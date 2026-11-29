import { useMutation } from '@tanstack/vue-query'
import { onScopeDispose } from 'vue'

import { Configuration, GenerationsApi, ResponseError } from '@/services'

const api = new GenerationsApi(new Configuration({ basePath: '' }))

export const useGenerationExportQuery = () => {
  const controller = new AbortController()

  const { mutateAsync, isPending, isError, error, variables } = useMutation({
    mutationFn: async (generationId: string) => {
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
      link.download = `generation-${generationId}.zip`
      document.body.append(link)

      try {
        link.click()
      } finally {
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    },
  })

  const exportGeneration = async (generationId: string) => {
    if (!generationId || isPending.value || controller.signal.aborted) return

    await mutateAsync(generationId).catch(() => undefined)
  }

  onScopeDispose(() => controller.abort())

  return {
    exportGeneration,
    isGenerationExportPending: isPending,
    isGenerationExportError: isError,
    generationExportError: error,
    generationExportId: variables,
  }
}
