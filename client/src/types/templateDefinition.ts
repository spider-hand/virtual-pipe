type RangeRule = { min: string; max: string }

export type TemplateRule =
  | { kind: 'choices'; values: string[] }
  | ({ kind: 'integer_range' | 'date_range' } & RangeRule)
  | ({ kind: 'decimal_range'; scale: number } & RangeRule)
  | ({ kind: 'timestamp_range'; timezone: string | null } & RangeRule)
  | { kind: 'sequence' | 'uuid' | 'boolean' }
  | {
      kind: 'faker'
      provider: 'text' | 'name' | 'address' | 'company' | 'email' | 'phone'
      locale: 'ja_JP' | 'en_US'
    }
  | { kind: 'foreign_key'; filename: string; column: string }
  | {
      kind: 'geometry'
      type: 'Point' | 'LineString' | 'Polygon'
      encoding: 'wkt' | 'ewkt' | 'wkb' | 'hex_wkb' | 'geojson'
      crs: string
    }

export interface TemplateColumn {
  name: string
  value_type: 'string' | 'integer' | 'decimal' | 'boolean' | 'date' | 'timestamp' | 'geometry'
  nullable: boolean
  rule: TemplateRule
}

export interface TemplateFile {
  filename: string
  format: 'csv' | 'parquet'
  source_row_count: number
  primary_key: string | null
  columns: TemplateColumn[]
}

export interface TemplateDefinition {
  files: TemplateFile[]
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const isOneOf = (value: unknown, choices: string[]): value is string =>
  typeof value === 'string' && choices.includes(value)

const isNullableString = (value: unknown) => value === null || typeof value === 'string'

const isRule = (value: unknown): value is TemplateRule => {
  if (!isRecord(value)) return false

  switch (value.kind) {
    case 'choices':
      return (
        Array.isArray(value.values) &&
        value.values.length > 0 &&
        value.values.every((item) => typeof item === 'string')
      )
    case 'integer_range':
    case 'decimal_range':
    case 'date_range':
    case 'timestamp_range':
      return (
        typeof value.min === 'string' &&
        typeof value.max === 'string' &&
        (value.kind !== 'decimal_range' ||
          (Number.isInteger(value.scale) && Number(value.scale) >= 0)) &&
        (value.kind !== 'timestamp_range' || isNullableString(value.timezone))
      )
    case 'sequence':
    case 'uuid':
    case 'boolean':
      return true
    case 'faker':
      return (
        isOneOf(value.provider, ['text', 'name', 'address', 'company', 'email', 'phone']) &&
        isOneOf(value.locale, ['ja_JP', 'en_US'])
      )
    case 'foreign_key':
      return typeof value.filename === 'string' && typeof value.column === 'string'
    case 'geometry':
      return (
        isOneOf(value.type, ['Point', 'LineString', 'Polygon']) &&
        isOneOf(value.encoding, ['wkt', 'ewkt', 'wkb', 'hex_wkb', 'geojson']) &&
        typeof value.crs === 'string' &&
        value.crs.trim().length > 0
      )
    default:
      return false
  }
}

const isColumn = (value: unknown): value is TemplateColumn =>
  isRecord(value) &&
  typeof value.name === 'string' &&
  isOneOf(value.value_type, [
    'string',
    'integer',
    'decimal',
    'boolean',
    'date',
    'timestamp',
    'geometry',
  ]) &&
  typeof value.nullable === 'boolean' &&
  isRule(value.rule)

const isFile = (value: unknown): value is TemplateFile =>
  isRecord(value) &&
  typeof value.filename === 'string' &&
  isOneOf(value.format, ['csv', 'parquet']) &&
  Number.isSafeInteger(value.source_row_count) &&
  Number(value.source_row_count) >= 0 &&
  isNullableString(value.primary_key) &&
  Array.isArray(value.columns) &&
  value.columns.length > 0 &&
  value.columns.every(isColumn)

export const parseTemplateDefinition = (value: unknown): TemplateDefinition | null => {
  if (
    !isRecord(value) ||
    !Array.isArray(value.files) ||
    !value.files.length ||
    !value.files.every(isFile)
  )
    return null

  return { files: value.files }
}
