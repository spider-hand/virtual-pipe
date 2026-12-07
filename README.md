# Virtual Pipe

![Demo](./assets/demo.gif)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md)

A local development tool for generating and exporting synthetic geospatial datasets for selected areas in Japan.

Prepare synthetic data for different product demos with minimal setup, including the attributes and related records needed to import into a data ingestion tool and populate demo screens.

## Motivation

I got the idea from a couple of things I noticed at work:

- We need realistic data for customer demos, but there are cases where we can’t use real customer data for compliance reasons.
- When a new feature or product needs different attributes, it often takes a while to prepare real data with those attributes.

Ultimately, this is just a personal project I built for fun outside work, so its practical usefulness may be limited.

## Assumptions

- Sample analysis uses best-effort inference to keep generation possible when the sample leaves details uncertain.
- Related entities are generated one-to-one so each record has a corresponding related record.
- Each input file represents one entity. Non-spatial files are treated as supplementary entities linked to a spatial entity through foreign keys. Non-spatial files without a foreign key relationship are rejected.

These assumptions aim to make generated datasets broadly usable across tools and reduce errors during import.

## Local setup

- [GNU Make](https://www.gnu.org/software/make/)
- [Docker with Compose v2](https://docs.docker.com/compose/install/)

For sample template analysis, create an API key in the [OpenAI dashboard](https://platform.openai.com/api-keys) and set it in the terminal where you run `make up`:

```sh
export OPENAI_API_KEY="your-api-key"
```

Docker Compose passes the key to the server and worker. If the app is already running, run `make up` again after setting the key.

For more details, see the [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart).

1. For district search, copy the five `N03-20260101` files (`.shp`, `.shx`, `.dbf`, `.prj`, and `.cpg`) into `data/`. [Nationwide MLIT download](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html)
2. From the repo root, run `make up`.
3. Open [localhost:5173](http://localhost:5173).
4. Open **Manage road data**, pick a region, and select **Download and activate** (or **Activate** if it’s already downloaded). Shikoku is a good first region.

To import road data from the terminal, use the same code for `<region>` in commands. Choose `hokkaido`, `tohoku`, `kanto`, `chubu`, `kansai`, `chugoku`, `shikoku`, `kyushu`, or `japan` for nationwide coverage.

```sh
make osm:download REGION=<region>
make osm:import REGION=<region>
```

Run `make down` to stop the app.

## Local development

- [Node.js 24.12+](https://nodejs.org/en) and [pnpm 10.32.1](https://pnpm.io/)
- [Python 3.14](https://www.python.org/downloads/) and [uv](https://docs.astral.sh/uv/)

From the repo root:

```sh
pnpm --dir client install --frozen-lockfile
uv sync --project server --locked
```

| Task             | Client                     | Server                     |
| ---------------- | -------------------------- | -------------------------- |
| Format           | `make client:format`       | `make server:format`       |
| Check formatting | `make client:format:check` | `make server:format:check` |
| Lint             | `make client:lint`         | `make server:lint`         |
| Run tests        | `make client:test`         | `make server:test`         |

Keep Docker running for server tests and code generation. After changing the API, regenerate the schema and client:

```sh
make server:schema
make client:api:generate
```

## Credits

- English municipal names were built using data from [JPGovStat](https://github.com/kensukesuzuki04/JPGovStat).
- Japan road extracts are provided by [Geofabrik](https://download.geofabrik.de/asia/japan.html).

## License

[MIT](LICENSE)

- Road and map data © OpenStreetMap contributors. [Open Database License](https://www.openstreetmap.org/copyright)
- Japan’s 2026 administrative boundaries come from the Ministry of Land, Infrastructure, Transport and Tourism (MLIT) and are licensed under CC BY 4.0. [Dataset and terms](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html)

Copyright (c) 2026-present, Akinori Hoshina
