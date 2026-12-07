# Virtual Pipe

![デモ](./assets/demo.gif)

[![ライセンス: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md)

日本国内で選択したエリアを対象に、合成地理空間データセットを生成・エクスポートするローカル開発ツールです。

製品デモに合わせて、データ取り込みツールへのインポートやデモ画面の表示に必要な属性と関連レコードを、少ない準備で用意できます。

## 開発の背景

趣味として作った個人プロジェクトなので、実用性は微妙かもしれませんが、アイデア自体は業務上の以下の課題からヒントを得ました。

- 顧客向けのデモには実データに近いデータが必要ですが、コンプライアンス上、実際の顧客データは使えない場合もあります。
- 新機能や新製品で異なる属性が必要になると、その属性を持つ実データを用意するのに時間がかかることがあります。

## 前提

- サンプルの分析では、サンプルだけでは詳細が確定できない場合もデータを生成できるよう、読み取れる情報をもとに推定します。
- 関連エンティティのレコードは、対応するレコードが一つずつ存在するように、1対1で生成します。
- 入力ファイル1つを1つのエンティティとして扱います。空間情報を含まないファイルは、外部キーで空間エンティティにひも付く補助エンティティとして扱います。外部キーによる関連付けがない場合は受け付けません。

これらの前提は、生成したデータセットをさまざまなツールで利用しやすくし、インポート時のエラーを減らすためのものです。

## ローカルセットアップ

- [GNU Make](https://www.gnu.org/software/make/)
- [Docker と Compose v2](https://docs.docker.com/compose/install/)

サンプルテンプレートを分析するには、[OpenAI ダッシュボード](https://platform.openai.com/api-keys)で API キーを作成し、`make up` を実行するターミナルで設定します。

```sh
export OPENAI_API_KEY="your-api-key"
```

Docker Compose がキーをサーバーとワーカーに渡します。アプリがすでに起動している場合は、キーを設定したあとに `make up` を再実行してください。

詳細は [OpenAI API のクイックスタート](https://developers.openai.com/api/docs/quickstart)を参照してください。

1. 地区検索を使うには、`N03-20260101` の5つのファイル（`.shp`、`.shx`、`.dbf`、`.prj`、`.cpg`）を `data/` にコピーします。[国土交通省の全国版ダウンロード](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html)
2. リポジトリのルートで `make up` を実行します。
3. [localhost:5173](http://localhost:5173) を開きます。
4. **道路データを管理**を開き、地域を選んで **ダウンロードしてアクティベート**（ダウンロード済みの場合は **アクティベート**）を選択します。最初に試す地域には四国がおすすめです。

ターミナルから道路データをインポートするには、両方のコマンドで `<region>` に同じ地域コードを指定します。指定できる値は `hokkaido`、`tohoku`、`kanto`、`chubu`、`kansai`、`chugoku`、`shikoku`、`kyushu`、全国を対象とする `japan` です。

```sh
make osm:download REGION=<region>
make osm:import REGION=<region>
```

アプリを停止するには `make down` を実行します。

## ローカル開発

- [Node.js 24.12 以上](https://nodejs.org/en)と [pnpm 10.32.1](https://pnpm.io/)
- [Python 3.14](https://www.python.org/downloads/) と [uv](https://docs.astral.sh/uv/)

リポジトリのルートで次のコマンドを実行します。

```sh
pnpm --dir client install --frozen-lockfile
uv sync --project server --locked
```

| 作業 | クライアント | サーバー |
| --- | --- | --- |
| フォーマット | `make client:format` | `make server:format` |
| フォーマットの確認 | `make client:format:check` | `make server:format:check` |
| リント | `make client:lint` | `make server:lint` |
| テストの実行 | `make client:test` | `make server:test` |

サーバーのテストとコード生成を行う際は、Docker を起動しておいてください。API を変更したあとは、スキーマとクライアントを再生成します。

```sh
make server:schema
make client:api:generate
```

## クレジット

- 市区町村名の英語表記は、[JPGovStat](https://github.com/kensukesuzuki04/JPGovStat) のデータをもとに作成しました。
- 日本の道路データの抽出ファイルは [Geofabrik](https://download.geofabrik.de/asia/japan.html) が提供しています。

## ライセンス

[MIT](LICENSE)

- 道路・地図データ © OpenStreetMap contributors. [Open Database License](https://www.openstreetmap.org/copyright)
- 日本の2026年版行政区域データは国土交通省が提供しており、CC BY 4.0 が適用されます。[データセットと利用条件](https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html)

Copyright (c) 2026-present, Akinori Hoshina
