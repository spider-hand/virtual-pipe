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
      type: 'Point' | 'LineString' | 'MultiLineString' | 'Polygon'
      encoding: 'wkt' | 'ewkt' | 'wkb' | 'hex_wkb' | 'geojson'
      crs: string
    }

export type TemplateColumn = { name: string } & (
  | { value_type: 'null' | 'empty'; nullable: true; rule: null }
  | {
      value_type: 'string' | 'integer' | 'decimal' | 'boolean' | 'date' | 'timestamp' | 'geometry'
      nullable: boolean
      rule: TemplateRule
    }
)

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
