import type { District, Prefecture } from '@/services'

export interface GenerationMapResult {
  generationId: string
  name: string
  area: District | Prefecture | null
  files: string[]
}

export interface EntityMapLayer {
  file: string
  color: string
  visible: boolean
}
