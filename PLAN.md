# Generate synthetic datasets from sample-derived templates

Status: Upload storage, completion notifications, asynchronous template analysis, and template listing implemented. Template editing and dataset generation remain unimplemented.

## Objective

Replace the need to define attributes individually with a workflow that infers an editable template from a group of sample files. Users select a template and an existing Japanese district or prefecture, preview the expected output, and generate related synthetic files matching that template.

The first release supports CSV and Parquet. Infer initial rules from sample data and let users edit the resulting template.

## Target behavior

### Templates and analysis

A template describes each output file's name, format, ordered columns, value types, nullability, allowed values or ranges, PK/FK definitions, and geometry type and storage representation. Store the source row counts and geometry size statistics needed by the generation defaults below.

- Parse the first 1,000 data rows of each file locally, excluding CSV headers, and serialize them as model input text. Preserve exact file/column names, original formats, column order, CSV cell text, Parquet schema metadata, identifiers, and the distinction between NULL and empty strings. Parquet sample values are converted to text for inference; exact value reproduction is not required. Represent binary geometry explicitly.
- Send all file samples together to the OpenAI Responses API and request a template through Structured Outputs. The model infers column types, nullability, choices/ranges, PK/FK assignments, and geometry interpretation.
- The prompt defines the supported template contract with examples and treats uploaded contents as data. Infer single-column PK/FK references using names and observed values; account for referenced rows potentially falling outside the sampled prefix. Leave assignments unset when there is no reasonable supported interpretation.
- Validate the returned template's executable structure: supported rules, valid ranges, existing reference targets, compatible key types, and acyclic dependencies. Save the result as the initial template, which users can edit. Inference accuracy is best-effort and limited to the supplied rows.
- Record original row counts and model identifier. Submitted row counts are derived as min(source_row_count, 1000). Original row counts drive generation counts; use a streaming record count for CSV when needed.
- Use Celery for asynchronous analysis with status and error reporting. Configure the OpenAI key and model through backend/worker environment variables.
- Bound file count, upload size, serialized input size, and API timeouts. Report oversized inputs clearly. Stored uploads are retained until explicitly deleted.

### Generation defaults

Generation runs locally from the saved template. Model files, columns, geometry types, and references independently of business categories such as pipes, valves, or facilities.

| Output | Initial behavior |
| --- | --- |
| Line | Use OSM road segments clipped to the selected area, as in the existing generator. |
| Point | Generate 10% of that sample file's row count, placed randomly on generated road lines. |
| Polygon | Generate 10% of that sample file's row count as randomly placed squares fully inside the selected area. |
| Non-spatial file | Generate the same number of rows as the sample file. |

For Point and Polygon counts, use `ceil(source_row_count * 0.1)` based on each original file's total row count: empty files produce zero rows; non-empty files produce at least one. Counts and square sizes are assigned automatically.

- Derive square area from the median of sample polygon areas, measured in a suitable metric coordinate system. Construct squares in metric coordinates, then convert to the required output CRS. Reposition or shrink them to fit the selected area, with bounded attempts and a clear failure if placement is impossible.
- Generate new PK values and assign FKs from generated target keys rather than copying source IDs. Generate referenced records before dependent records.
- When a Point references a Line, place it on the referenced generated line and assign that line's PK. Otherwise, place it on a generated road line.
- Keep generated geometry inside the selected area and preserve the template's supported geometry storage representation. Additional spatial entities do not need map rendering.
- Save the template definition used by each generated dataset so later template edits cannot change that dataset's export. Reuse a saved random seed to support repeatable generation for unchanged inputs.

Composite keys, cyclic references, non-key column correlations, sample-derived count ratios, polygon overlap avoidance, and additional spatial placement relationships are outside this release.

## Implementation milestones

### 0. Store sample uploads

- [x] Configure persistent RustFS storage, a private sample bucket, and local browser CORS.
- [x] Create an initial template record with a user-supplied name, `uploading` status, and expected file count, and issue presigned PUT URLs for CSV/Parquet files under `{template_id}/`.
- [x] Keep the model in the initial migration, update OpenAPI and the generated client.

Frontend uploads remain unimplemented. Uploaded files remain until explicitly deleted.

### 1. Define and persist editable templates

- [x] Define the template contract and supported column generation rules, reusing existing attribute-generation behavior where appropriate.
- [ ] Define supported CSV/Parquet type representations and geometry encodings/CRS handling. Preserve ordered columns, leading-zero string IDs, numeric precision, and NULL behavior. Report unsupported representations clearly.
- [ ] Add persistence and REST APIs for creating, listing, retrieving, and editing templates.
- [x] List templates with saved definitions and optional status filtering; retain single-template analysis status retrieval.
- [ ] Add executable-contract validation and representative multi-file fixtures covering Line, Point, Polygon, a non-spatial table, and PK/FK references.

Completion: a hand-authored multi-file template can be saved, edited, and retrieved with ordered columns, nullable values, and PK/FK definitions intact; unsupported or inconsistent rules produce useful validation errors.

### 2. Analyze uploads and infer templates

- [x] Add a RustFS object-created webhook. Compare stored objects under `{template_id}/` with the expected file count and atomically transition the template state before enqueueing analysis to avoid duplicate notification processing. No periodic reconciliation or automatic queue recovery is required for this local tool.
- [x] Register the Celery analysis task. Claim queued jobs atomically and transition through `analyzing` to `succeeded` or `failed`; record queue publishing failures as `failed` with a reason. A process stopping between the database commit and queue publishing can leave a template `queued` without a job.
- [x] Read grouped uploads from RustFS, parse and serialize the first 1,000 rows of CSV/Parquet locally, retain original row counts, and run asynchronous analysis jobs using Celery.
- [x] Define the inference prompt and structured result contract for column rules, PK/FK assignments, and geometry interpretation.
- [x] Integrate the OpenAI Responses API and backend/worker configuration. Validate and save returned templates with analysis metadata.
- [x] Set upload/input-size limits. Handle malformed files, unsupported representations, queue failure, missing credentials, provider refusal, incomplete responses, timeouts, and rate limits with actionable errors and bounded retries for transient failures.

Completion: a mixed CSV/Parquet group produces a retrievable editable template using at most 1,000 data records per file while retaining original row counts, Japanese text, leading-zero IDs, nulls, and multiline CSV cells. Empty files and oversized inputs have defined outcomes. Mocked API responses verify that valid assignments are saved, invalid/incomplete outputs and provider failures are reported, stored inputs remain available, and retries do not create duplicate templates.

### 3. Generate related datasets from templates

- [ ] Extend dataset storage beyond a single pipe collection to support named spatial and non-spatial tables while preserving existing saved datasets.
- [ ] Generate attributes, new keys, and references in dependency order using the generation defaults above.
- [ ] Snapshot the template and seed for each generation. Handle empty reference targets, missing roads, and impossible placements explicitly rather than emitting invalid references or geometry.
- [ ] Reuse background generation and status reporting. Make retries safe and expose success only when the complete dataset is available.

Completion: a fixture template generates unique PKs, valid FKs, correct rounded/zero row counts, points on referenced lines, and squares inside the area. Unchanged inputs and seeds reproduce logical output; retries are safe, and missing roads, empty reference targets, or placement failures leave no partially successful dataset.

### 4. Add the upload, edit, preview, and generation workflow

- [ ] Add upload controls, analysis status, editable template details including PK/FK assignments and analysis issues, and saved-template selection.
- [ ] Show expected file structure and a small synthetic data preview using the same backend generation logic. Keep references consistent within previews.
- [ ] Connect template selection to the existing district/prefecture selection and generation feedback. Individual attribute entry is no longer required in this workflow.
- [ ] Keep existing map interactions; additional Point/Polygon map layers are not required.
- [ ] Add accessible loading, empty, and error states for uploads, templates, previews, and generation.

Completion: users can upload samples, inspect/edit and revisit a template after reload, select it, preview related rows, choose an area, and generate a dataset. Empty lists and analysis/generation errors provide actionable feedback; existing map interactions remain usable.

### 5. Export multiple files and verify the complete workflow

- [ ] Export all declared files together in a ZIP, preserving supported filenames, per-file CSV/Parquet formats, ordered columns, types, nulls, and geometry representations. Handle unsafe or colliding filenames explicitly.
- [ ] Verify generated PK/FK integrity and read exported files back to check their contracts.
- [ ] Preserve existing dataset viewing and legacy exports; verify later template edits cannot alter historical output.
- [ ] Document OpenAI environment configuration, external transmission of sampled rows, the 1,000-row policy and accepted inference limitations, supported file/geometry representations, template editing, resource limits, and explicit upload deletion.
- [ ] Run a manual end-to-end smoke test with non-sensitive samples and a configured OpenAI account. Verify template editing, generation, and export work without API access once a template exists.

Completion: upload-to-export works for the representative multi-file group. Reading the ZIP contents back confirms filenames, formats, ordered schemas, values, and references. Existing downloads remain usable, template edits leave historical exports unchanged, and supported-format limits are documented.

## Analysis contract and limits

- The English inference prompt and strict Pydantic response contract live in the backend. The definition stores ordered files and columns, generation rules, single-column keys, and geometry interpretation. Locally measured source metadata is merged after response validation.
- Unknown column types use `unknown`; unresolved rules, keys, nullability, and geometry settings use `null`. No issues field is stored. A successfully analyzed template may still need editing before generation.
- Rules include choices, integer/decimal/date/timestamp ranges, boolean, sequence classification (without source numbering or formatting settings), UUID, Faker categories, foreign keys, and geometry. Timestamp rules support ISO/Parquet datetime representations and preserve timezone awareness. Generated timestamps use whole seconds; source fractional-second precision is not inferred. Faker categories are text, name, address, company, email, and phone, with ja_JP or en_US locales; generation is not implemented yet.
- CSV supports UTF-8 (including BOM) and CP932; original cell text and multiline fields are retained. Parquet uses PyArrow and includes serialized Arrow schema metadata, textual sample values and explicit hex binary values. Arrow handles value-to-text conversion without custom precision-preservation code.
- Each file contributes at most its first 1,000 data rows. Total CSV record counts are measured locally; Parquet row counts come from metadata. Empty tables with valid columns are accepted; missing or duplicate column names are rejected.
- Analysis accepts at most 20 files, 20 MiB per file, 100 MiB total stored input, and 2 MiB of serialized sample input. Limits are checked again while downloading; excess input fails without silently truncating columns or values.
- Configure OPENAI_API_KEY and optionally OPENAI_MODEL (default gpt-6.1-sol) for the server and worker. Calls use Responses Structured Outputs, store=false, a 60-second SDK timeout, and at most two SDK retries for transient errors.
- Source files remain in storage. Duplicate jobs do not repeat analysis. Worker interruption after claiming a job can leave it analyzing; automatic recovery is not included.
- Definition and analysis metadata are integrated into the initial migration. Editing an already applied initial migration does not update an existing database; it requires an explicit schema update or a fresh development database.
