# Product Dataset (PoC)

## Purpose
Define a small, retrieval-friendly product catalog dataset for style recommendation and future RAG experiments.

## Status
- Local PoC dataset and embedding assets are implemented.
- Current active files:
  - `metadata/metadata.json`
  - `data/embeddings.npy`
  - `data/embeddings_meta.json`
- Current dataset size: 20 products.

## Current Coverage Snapshot (2026-03-06)
- Category split:
  - `upper`: 8
  - `bottom`: 7
  - `overall`: 5
- Gender split:
  - `male`: 5
  - `female`: 7
  - `unisex`: 8
- Occasion counts:
  - `daily`: 16
  - `office`: 6
  - `date`: 5
  - `vacation`: 4
  - `festival`: 3
  - `formal`: 3

## Density Targets for Next Iteration (PoC Practical)
- Prioritize sparse slices before broad expansion:
  - increase `bottom x office/formal/date` coverage first
  - fill gender gaps in those slices
- Suggested short-term target:
  - add 12 to 20 products focused on sparse slices
  - keep metadata fields complete (`style_tags`, `style_keywords`, `occasion`, `season`, `match`, `images`)

## PoC Scope
- Keep schema compact and explainable.
- Use environment variables for runtime paths and versions when implementation is added.
- Do not store raw end-user messages in dataset rows.

## Current Local Schema (Implemented)
Current `metadata/metadata.json` product objects include:
- `product_id`
- `category_code`
- `category_label`
- `gender`
- `name`
- `brand`
- `price_band`
- `color`
- `fit`
- `material`
- `season`
- `style_tags`
- `style_keywords`
- `occasion`
- `desc`
- `match`
- `images`

Each `images` item includes:
- `container`
- `blob`
- `role`

## Recommended File Layout
```text
datasets/
  products/
    products_v1.ndjson
    products_v1_manifest.json
```

## Canonical Schema
| Field | Type | Required | Notes |
|---|---|---|---|
| `product_id` | string | yes | Stable unique ID, ASCII-safe |
| `sku` | string | yes | Merchant SKU |
| `brand` | string | yes | Brand name |
| `category` | string | yes | Example: `outer`, `top`, `bottom`, `shoes` |
| `sub_category` | string | no | Example: `blazer`, `cardigan` |
| `title` | string | yes | Product title |
| `description` | string | yes | Cleaned product description |
| `style_tags` | string[] | yes | Example: `["minimal","office"]` |
| `occasion_tags` | string[] | no | Example: `["office","date"]` |
| `season_tags` | string[] | no | Example: `["spring","fall"]` |
| `color_tags` | string[] | no | Normalized color families |
| `fit_tags` | string[] | no | Example: `["relaxed","slim"]` |
| `material_tags` | string[] | no | Example: `["cotton","wool"]` |
| `price` | number | no | Numeric price |
| `currency` | string | no | ISO currency code, example `KRW` |
| `availability` | string | no | Example: `in_stock`, `out_of_stock` |
| `image_url` | string | no | Product image URL |
| `product_url` | string | no | Product detail page URL |
| `embedding_text` | string | yes | Concatenated retrieval text |
| `updated_at` | string | yes | ISO-8601 UTC timestamp |

## Minimal Validation Rules
- `product_id` must be unique in a dataset version.
- `embedding_text` must not be empty.
- `style_tags` must contain at least one tag.
- `updated_at` must include timezone (UTC recommended).
- File and blob names should stay ASCII-safe.

## Example Row (NDJSON)
```json
{"product_id":"P-000123","sku":"JK-23-001","brand":"FittingSpace","category":"outer","sub_category":"blazer","title":"Single Breasted Blazer","description":"Structured blazer for smart-casual and office wear.","style_tags":["minimal","office"],"occasion_tags":["office"],"season_tags":["spring","fall"],"color_tags":["navy"],"fit_tags":["regular"],"material_tags":["poly","rayon"],"price":129000,"currency":"KRW","availability":"in_stock","image_url":"https://example.com/p/000123.jpg","product_url":"https://example.com/p/000123","embedding_text":"single breasted blazer minimal office navy regular fit smart casual","updated_at":"2026-03-05T00:00:00Z"}
```

## Manifest Example
```json
{
  "dataset_name": "products",
  "version": "v1",
  "row_count": 1,
  "generated_at": "2026-03-05T00:00:00Z",
  "checksum_sha256": "<file-checksum>"
}
```
