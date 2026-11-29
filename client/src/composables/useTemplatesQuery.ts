import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, ref } from 'vue'

import { Configuration, ResponseError, TemplatesApi } from '@/services'

const api = new TemplatesApi(new Configuration({ basePath: '' }))

const templateStatusKey = (id: string) => ['templates', 'status', id] as const

const isNotFound = (error: unknown) =>
  error instanceof ResponseError && error.response.status === 404

export const useTemplatesQuery = () => {
  const client = useQueryClient()

  const templateId = ref('')

  const isTemplateUploadFailed = ref(false)

  const controller = new AbortController()

  const { mutateAsync, isPending, isError } = useMutation({
    mutationFn: async ({ name, files }: { name: string; files: File[] }) => {
      const accepted = await api.createTemplate(
        { templateCreate: { name: name.trim(), filenames: files.map((file) => file.name) } },
        { signal: controller.signal },
      )
      if (controller.signal.aborted) return

      client.setQueryData(templateStatusKey(accepted.id), {
        id: accepted.id,
        status: accepted.status,
      })
      templateId.value = accepted.id

      try {
        for (const file of files) {
          const upload = accepted.uploads.find(({ filename }) => filename === file.name)
          if (!upload) throw new Error('Missing upload URL')

          const response = await fetch(upload.url, {
            method: 'PUT',
            body: file,
            signal: controller.signal,
            credentials: 'omit',
          })
          if (!response.ok) throw new Error('Upload failed')
        }
      } catch (error) {
        isTemplateUploadFailed.value = true
        await client.cancelQueries({ queryKey: templateStatusKey(accepted.id) })
        throw error
      }
    },
  })

  const { data, error } = useQuery({
    queryKey: computed(() => templateStatusKey(templateId.value)),
    queryFn: ({ queryKey: [, , id], signal }) =>
      api.getTemplateStatus({ id }, { signal, cache: 'no-store' }),
    enabled: computed(() => Boolean(templateId.value) && !isTemplateUploadFailed.value),
    staleTime: Infinity,
    refetchInterval: ({ state }) =>
      !isTemplateUploadFailed.value &&
      ['uploading', 'queued', 'analyzing'].includes(state.data?.status ?? '') &&
      !isNotFound(state.error)
        ? 10_000
        : false,
    refetchIntervalInBackground: true,
  })

  const templateStatus = computed(() => {
    if (isTemplateUploadFailed.value) return 'uploadFailed'
    if (isPending.value) return templateId.value ? 'uploading' : 'submitting'
    if (isError.value) return 'submitFailed'
    if (!templateId.value) return 'idle'
    if (error.value) return isNotFound(error.value) ? 'notFound' : 'statusUnavailable'

    return data.value?.status ?? 'uploading'
  })

  const isTemplateBusy = computed(
    () =>
      isPending.value ||
      ['uploading', 'queued', 'analyzing', 'statusUnavailable'].includes(templateStatus.value),
  )

  const createTemplate = async (input: { name: string; files: File[] }) => {
    if (isTemplateBusy.value || controller.signal.aborted) return

    templateId.value = ''
    isTemplateUploadFailed.value = false
    await mutateAsync(input).catch(() => undefined)
  }

  onScopeDispose(() => controller.abort())

  return {
    templateStatus,
    templateFailureReason: computed(() => data.value?.failureReason ?? ''),
    isTemplatePending: isPending,
    isTemplateBusy,
    createTemplate,
  }
}
