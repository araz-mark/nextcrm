# Products & Services (Catalog) — Design & Implementation Strategy

Status: **schema applied (`0006_catalog` + `0007_catalog_image_primary_scope`, RLS + indexes verified); backend service + API implemented and mounted on the gateway; frontend pending**.
Decisions locked: 2026-12-23.
Audience: whoever (human or Qoder) next touches the catalog, its migration,
its services, or the chatbot/voice-bot retrieval layer.

> **Rule for future changes:** read this file before changing catalog schema,
> service rules, API shape, or bot retrieval. If a change alters the schema,
> the invariants, or the API, update this file in the same change. Never
> silently diverge from what is written here.

---

## 1. Locked decisions

| # | Decision | Choice |
|---|---|---|
| 1 | Data model | **Unified** `catalog_items` table (`item_type = product \| service`) + shared child tables. No separate `products` / `services` tables. |
| 2 | Images | **Supabase Storage** (upload endpoint + adapter). The storage env vars are added to `backend/env.development`. |
| 3 | RAG | **pgvector extension installed now** (manual SQL below). The `catalog_rag_chunks` table + chunking/embedding logic is **deferred** to migration `0008` and implemented only when the chatbot is connected. |
| 4 | Delete semantics | **Hard `DELETE` cascades** (variants, options, images, modifiers) because nothing references catalog rows yet. **`status = 'archived'`** is the soft-hide path (kept, restorable, hidden from lists & bots). |
| 5 | Currency | Default **`PKR`** (Pakistan launch). Allowed set: `PKR`, `USD`, `GBP`, `SAR`, `AED`. Enforced by CHECK constraints. `tenants.default_currency` added with default `PKR`. |

### Why unified

- One corpus for RAG/chatbot: "do you sell X / offer Y / have it on the menu" hits one index.
- Restaurants are hybrids (dish = product-like, catering package = service-like) — one model covers both.
- Categories, images, variants, modifiers, search and embeddings are written once.
- Type-specific behavior is narrow: a few flags/columns plus `attributes jsonb`.

### Variants vs Modifiers (the Shopify split — keep it clean)

| | `catalog_variants` | `catalog_modifier_groups` / `catalog_modifier_options` |
|---|---|---|
| Purpose | Stock-bearing, SKU-level options | Non-stock configuration / price add-ons |
| Examples | Shoe sizes/colours, service packages, bottle sizes | Pizza toppings, crust, gift wrap, "same-day filing" |
| Own price / SKU / barcode / stock | Yes | No — `price_delta` only (`+1.50`, may be negative) |
| Per item | At least 1 (auto-created `Default` variant) | Zero or more |

Rule of thumb: if the option changes the physical SKU → **variant**.
If it configures the same SKU → **modifier**.

---

## 2. Schema (migration `0006_catalog`, revises `0005_lead_tags`)

Conventions match existing migrations: UUID PK `gen_random_uuid()`,
`timestamptz` `created_at`/`updated_at` on **every** table kept current by the
shared `set_updated_at()` trigger from `0001_baseline`, `numeric(12,2)` money,
snake_case constraint names (`uq_`, `ck_`, `ix_`, `fk_`), enums named lower-case,
deny-by-default RLS (enable + revoke `anon`/`authenticated` + single
`service_role` policy) on every new table.

### 2.1 Enum types

| Type | Values |
|---|---|
| `catalogitemtype` | `product`, `service` |
| `catalogitemstatus` | `draft`, `active`, `archived` |
| `servicelocationtype` | `on_site`, `remote`, `customer_location` |
| `modifierseltype` | `single`, `multiple` |

### 2.2 Table graph

```
tenants
  ├── default_currency (new column, char(3), default 'PKR')
  └── catalog_categories (self-referencing tree: Menu > Starters)
  └── catalog_items (item_type: product | service)
        ├── catalog_item_options      (option definitions: Size, Color)
        ├── catalog_variants          (SKU rows: price, stock, barcode, option_values)
        ├── catalog_item_images       (item-level and variant-level)
        └── catalog_modifier_groups
              └── catalog_modifier_options
  (migration 0008, later) catalog_rag_chunks
```

Every child table carries a denormalized `tenant_id` (FK `tenants.id`, CASCADE)
so every query and index leads with `tenant_id` and never needs a join to scope.

### 2.3 Currency

```sql
ALTER TABLE tenants ADD COLUMN default_currency char(3) NOT NULL DEFAULT 'PKR';
ALTER TABLE tenants ADD CONSTRAINT ck_tenants_default_currency_allowed
  CHECK (default_currency IN ('PKR','USD','GBP','SAR','AED'));
```

`catalog_items.currency` is `char(3) NOT NULL DEFAULT 'PKR'` with the same
CHECK (`ck_catalog_items_currency_allowed`). One currency per item; all its
variants/modifiers are in that currency. New items default to the owning
tenant's `default_currency` when the client omits `currency`.
Single source of truth for the allowed list in Python: `SUPPORTED_CURRENCIES`
in the catalog contracts module (must mirror the CHECK constraint).

### 2.4 `catalog_categories`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | `gen_random_uuid()` |
| `tenant_id` | uuid FK → tenants | CASCADE, not null |
| `parent_id` | uuid FK → self | nullable, `ON DELETE SET NULL`; service enforces same tenant, no cycles, max depth 3 |
| `name` | varchar(120) | not null, not blank |
| `slug` | varchar(140) | not null, stable like `lead_sources.slug` |
| `description` | text | null |
| `image_url` | text | null |
| `position` | int | not null default 0 |
| `is_active` | bool | not null default true |
| `created_at`, `updated_at` | timestamptz | trigger |

Constraints: `uq_catalog_categories_tenant_slug (tenant_id, slug)`,
`ck_catalog_categories_name_not_blank`.
Indexes: `ix_catalog_categories_tenant_parent_position (tenant_id, parent_id, position)`.
Delete rule: refuse (409) when the category still has children; items in a
deleted category are detached by the FK's `ON DELETE SET NULL`.

### 2.5 `catalog_items`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid FK → tenants | CASCADE |
| `category_id` | uuid FK → catalog_categories | nullable, `ON DELETE SET NULL` |
| `item_type` | `catalogitemtype` | `product` \| `service` |
| `name` | varchar(200) | not null |
| `slug` | varchar(220) | unique per tenant, generated once at create, stable across renames |
| `short_description` | varchar(500) | null — one-liner for cards & bot answers |
| `description` | text | null — long copy / RAG body |
| `brand` | varchar(150) | null |
| `status` | `catalogitemstatus` | default `draft` |
| `currency` | char(3) | default `'PKR'`, CHECK in allowed list |
| `taxable` | bool | default true |
| `tax_rate` | numeric(5,4) | null = tenant default; CHECK 0–1 when not null |
| `track_inventory` | bool | default false (gates whether `variants.stock_quantity` matters) |
| `requires_shipping` | bool | default false |
| `is_digital` | bool | default false |
| `is_bookable` | bool | default false (services, restaurant reservations) |
| `duration_minutes` | int | null, services (variant overrides) |
| `buffer_minutes` | int | null, services setup/cleanup |
| `location_type` | `servicelocationtype` | null |
| `deposit_required` | bool | default false |
| `deposit_amount` | numeric(12,2) | null, CHECK >= 0 |
| `cancellation_policy` | text | null |
| `is_featured` | bool | default false |
| `tags` | text[] | not null default `'{}'` — GIN index |
| `attributes` | jsonb | not null default `'{}'` — industry-specific specs, GIN `jsonb_path_ops` |
| `search_tsv` | tsvector | GENERATED ALWAYS (see below), GIN index |
| `created_at`, `updated_at` | timestamptz | trigger |

**No prices on the item.** Price lives on variants only (single source of
truth). The API derives `price_min` / `price_max` from active variants; a list
shows "From 9.50" or "Quote" when all prices are null.

`search_tsv` generated column (STORED). Note: the built-in `array_to_string`
is STABLE on Postgres and is rejected in generated columns, so `0006_catalog`
creates a tiny IMMUTABLE wrapper `catalog_tags_text(text[])`
(`LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = ''`, calls
`pg_catalog.array_to_string(tags, ' ')`; dropped in the downgrade):

```sql
search_tsv tsvector GENERATED ALWAYS AS (
  setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
  setweight(to_tsvector('english', coalesce(short_description, '')), 'B') ||
  setweight(to_tsvector('english', coalesce(description, '')), 'C') ||
  setweight(to_tsvector('english', coalesce(catalog_tags_text(tags), '')), 'B')
) STORED
```

`attributes` is intentionally not in `search_tsv` (jsonb is not usable in an
immutable tsvector expression without additional config); it is filtered with
jsonb containment and is embedded later at RAG chunk time.

Constraints:
- `uq_catalog_items_tenant_slug (tenant_id, slug)`
- `ck_catalog_items_name_not_blank`
- `ck_catalog_items_currency_allowed`
- `ck_catalog_items_service_not_shippable`: `item_type = 'product' OR requires_shipping = false`

Indexes:
- `ix_catalog_items_tenant_type_status_created (tenant_id, item_type, status, created_at, id)` — list/filter/paging
- `ix_catalog_items_tenant_category (tenant_id, category_id)`
- `ix_catalog_items_tags_gin` USING gin (`tags`)
- `ix_catalog_items_attributes_gin` USING gin (`attributes jsonb_path_ops`)
- `ix_catalog_items_search_tsv_gin` USING gin (`search_tsv`)
- `ix_catalog_items_name_trgm` USING gin (`name` `gin_trgm_ops`) — created via the same `pg_trgm` extnamespace DO-block pattern used in `0001_baseline`

### 2.6 `catalog_item_options` (variant option definitions)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid | |
| `item_id` | uuid FK → catalog_items | CASCADE |
| `name` | varchar(80) | e.g. `Size`, `Color` |
| `position` | int | not null default 0 |
| `created_at`, `updated_at` | timestamptz | trigger |

`uq_catalog_item_options_item_name (item_id, name)`,
`ck_catalog_item_options_name_not_blank`.
Service enforces max 3 options per item.

### 2.7 `catalog_variants`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid | |
| `item_id` | uuid FK → catalog_items | CASCADE |
| `title` | varchar(200) | `Default`, `Large / Black` |
| `option_values` | jsonb | not null default `'{}'` — `{"Size":"Large","Color":"Black"}` |
| `sku` | varchar(100) | null, stored UPPERCASE trimmed by service |
| `barcode` | varchar(64) | null (UPC/EAN/GTIN) |
| `price` | numeric(12,2) | null = quote-only; CHECK >= 0 |
| `compare_at_price` | numeric(12,2) | null — list/strikethrough price |
| `cost_price` | numeric(12,2) | null — margin reporting |
| `stock_quantity` | int | null; CHECK >= 0; meaningful only when item `track_inventory = true` |
| `weight_grams` | int | null |
| `duration_minutes` | int | null — overrides item duration (service packages) |
| `attributes` | jsonb | not null default `'{}'` — per-variant specs |
| `is_default` | bool | not null default false |
| `is_active` | bool | not null default true |
| `position` | int | not null default 0 |
| `created_at`, `updated_at` | timestamptz | trigger |

Constraints / indexes:
- `uq_catalog_variants_item_title (item_id, title)`
- `ck_catalog_variants_price_non_negative`, `ck_catalog_variants_stock_non_negative`
- `ck_catalog_variants_compare_at_ge_price`: `compare_at_price IS NULL OR price IS NULL OR compare_at_price >= price`
- `uq_catalog_variants_tenant_sku`: UNIQUE `(tenant_id, sku) WHERE sku IS NOT NULL`
- `uq_catalog_variants_one_default`: UNIQUE `(item_id) WHERE is_default`
- `ix_catalog_variants_tenant_item_position (tenant_id, item_id, position)`
- `ix_catalog_variants_option_values_gin` USING gin (`option_values jsonb_path_ops`)

### 2.8 `catalog_item_images`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid | |
| `item_id` | uuid FK → catalog_items | CASCADE |
| `variant_id` | uuid FK → catalog_variants | nullable, CASCADE |
| `url` | text | not null — resolved URL used by frontend & RAG |
| `storage_path` | text | null — Supabase Storage key when uploaded |
| `alt_text` | varchar(255) | null — matters for accessibility & RAG |
| `mime_type` | varchar(80) | null |
| `width`, `height` | int | null |
| `size_bytes` | bigint | null |
| `checksum_sha256` | char(64) | null |
| `position` | int | not null default 0 |
| `is_primary` | bool | not null default false |
| `created_at`, `updated_at` | timestamptz | trigger |

- `uq_catalog_item_images_one_primary`: UNIQUE `(item_id) WHERE is_primary AND variant_id IS NULL` (narrowed by `0007_catalog_image_primary_scope`; item-level primary only, variants use the next index)
- `uq_catalog_item_images_one_primary_per_variant`: UNIQUE `(variant_id) WHERE is_primary AND variant_id IS NOT NULL`
- `ix_catalog_item_images_tenant_item_position (tenant_id, item_id, position)`
- CHECK `variant_id IS NULL OR ...` is tenant-consistent (service-enforced; the
  variant must belong to the same item).

### 2.9 `catalog_modifier_groups`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid | |
| `item_id` | uuid FK → catalog_items | CASCADE |
| `name` | varchar(100) | `Choose size`, `Extra toppings`, `Add-ons` |
| `selection_type` | `modifierseltype` | `single` \| `multiple` |
| `is_required` | bool | not null default false |
| `min_select` | smallint | not null default 0 |
| `max_select` | smallint | null = unlimited |
| `position` | int | not null default 0 |
| `created_at`, `updated_at` | timestamptz | trigger |

- `uq_catalog_modifier_groups_item_name (item_id, name)`
- `ck_catalog_modifier_groups_name_not_blank`
- `ck_catalog_modifier_groups_min_non_negative`
- `ck_catalog_modifier_groups_max_ge_min`: `max_select IS NULL OR max_select >= min_select`
- `ck_catalog_modifier_groups_single_max_one`: `selection_type = 'multiple' OR max_select IS NULL OR max_select <= 1`

### 2.10 `catalog_modifier_options`

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `tenant_id` | uuid | |
| `group_id` | uuid FK → catalog_modifier_groups | CASCADE |
| `name` | varchar(100) | `Large`, `Extra cheese` |
| `price_delta` | numeric(12,2) | not null default 0 (may be negative, e.g. small size −2.00) |
| `is_default` | bool | not null default false |
| `is_active` | bool | not null default true |
| `position` | int | not null default 0 |
| `created_at`, `updated_at` | timestamptz | trigger |

- `uq_catalog_modifier_options_group_name (group_id, name)`
- `ck_catalog_modifier_options_name_not_blank`

### 2.11 RLS + triggers

All 7 tables: `ENABLE ROW LEVEL SECURITY`, revoke `anon`/`authenticated`,
single `<table>_service_role_all` policy for `service_role` — copy the
DO-block from `0004_lead_sources.py` and loop over:
`catalog_categories, catalog_items, catalog_item_options, catalog_variants,
catalog_item_images, catalog_modifier_groups, catalog_modifier_options`.

One `BEFORE UPDATE` trigger per table calling the shared
`set_updated_at()` (created in `0001_baseline`).

---

## 3. Service-layer invariants (must hold on every write)

1. **At least one variant per item.** On create with no `variants`, the service
   creates one: `title='Default'`, `is_default=true`, `option_values={}`.
   If variants are supplied, exactly one must be default (service flags the
   first if none is marked; rejects more than one).
2. **Options ↔ variants consistency.** Max 3 options per item (Shopify rule).
   When an item declares options, every variant must carry every option key
   with a non-empty value, and every key/value must match the declared
   `catalog_item_options` names. Unknown keys or blank values are rejected.
3. **Replace semantics for nested collections in PATCH.**
   `variants`, `options`, `images`, `modifier_groups` are authoritative when
   present in the body: entries with `id` are updated, entries without `id`
   are inserted, existing rows whose id is absent are deleted. A field omitted
   from the body is left untouched. No-op exception: deleting the last variant
   is rejected (or the default variant is retained with a validation error).
   Deleting an `catalog_item_images` row also best-effort deletes its Supabase
   Storage object (log a warning on failure, never fail the request).
4. **Slug.** Generated once from `name` at create (lower_snake_case, same
   `_slugify` approach as `source_service.py`, suffixes `_2`, `_3` on
   collision), never changes on rename. Skip collisions via the same
   `SELECT ... FOR UPDATE` pre-check + unique constraint translation pattern.
5. **SKU.** Trimmed and uppercased by the service; empty becomes `NULL`
   (partial unique index ignores nulls). Duplicate SKU in a tenant → 409
   `RESOURCE_ALREADY_EXISTS` mapped from `uq_catalog_variants_tenant_sku`.
6. **Price derivation.** `price_min`/`price_max` computed from active variants
   (`variant.is_active = true`) at read time; if none has a price the item is
   quote-only (`price_min = price_max = null`). Discount percent is derived
   (`1 - price / compare_at_price`), never stored.
7. **Variant duration** overrides `catalog_items.duration_minutes`.
8. **Stock semantics.** Stock is only meaningful on variants and only when
   `item.track_inventory = true`. `stock_quantity = NULL` means "not tracked".
   Services and menu dishes normally have `track_inventory = false`.
9. **Modifier rules.** `single` → `max_select` forced to 1 (or null);
   `is_required = true` → `min_select >= 1`; `multiple` → `min_select <= max_select`
   when max is set; `price_delta` may be negative.
10. **Category tree.** Parent must belong to the same tenant, no cycles, max
    depth 3. Delete refused if the category has children; items are detached
    by FK (`SET NULL`).
11. **Archive vs delete.**
    - `status = 'archived'` hides the item from default lists, default search
      and bot answers; it stays in the DB and can be restored to `draft`/`active`.
    - `DELETE /items/{id}` hard-deletes the item and cascades to options,
      variants, images and modifier groups. Allowed because no orders/bookings
      reference items yet. **When orders/bookings/lead links are added, revisit
      this: block hard delete when a row is referenced** (documented in §9).
12. **Tenant scoping.** Every query filters `tenant_id = %s`; every id in the
    body (category, variant, image, modifier group) is validated to belong to
    the same tenant and item. Another tenant's id answers 404
    (`RESOURCE_NOT_FOUND`), never 403, matching `source_service.py`.
13. **Permissions.** Reads: any authenticated tenant member
    (`get_current_user`). Writes: `require_role(UserRole.ADMIN)`. Superadmin
    rejected (no tenant) like sources/stages/tags.

---

## 4. Data storage examples per industry

### 4.1 Ecommerce — "AeroRunner Pro" shoe

- `catalog_items`: `item_type='product'`, `track_inventory=true`,
  `requires_shipping=true`, `status='active'`, `tags=['running','men']`,
  `attributes={"material":"mesh","waterproof":true}`.
- `catalog_item_options`: `Size`, `Color`.
- `catalog_variants`:
  - `{"Size":"9","Color":"Black"}` — SKU `AR-PR-BLK-9`, price 129.00, compare_at 159.00, stock 12, weight 320 g.
  - `{"Size":"9","Color":"White"}` — SKU `AR-PR-WHT-9`, price 129.00, compare_at 159.00, stock 3.
  - `{"Size":"10","Color":"Black"}` — …
- `catalog_item_images`: 3 item-level photos + 1 primary per colour variant (`variant_id` set).
- Discount = `compare_at_price` (list price) vs `price` (selling).

### 4.2 Services — accounting firm / salon

- `catalog_items`: `item_type='service'`, `is_bookable=true`, `duration_minutes=60`,
  `buffer_minutes=15`, `location_type='remote'`, `deposit_required=true`,
  `deposit_amount=25.00`, `cancellation_policy=...`, `track_inventory=false`,
  `attributes={"documents_needed":["P60","ID"],"turnaround_days":3}`.
- `catalog_variants`:
  - `Standard (60 min)` — price 120.00, duration 60
  - `Self-Employed (90 min)` — price 220.00, duration 90
- `catalog_modifier_groups`: `Add-ons` (multiple) → `Same-day filing +40.00`,
  `Document review +25.00`.

### 4.3 Restaurant — "Margherita Pizza"

- `catalog_categories`: `Menu > Pizzas`.
- `catalog_items`: `item_type='product'`, `requires_shipping=false`,
  `track_inventory=false`, `tags=['vegetarian']`,
  `attributes={"calories":780,"allergens":["gluten","dairy"],"dietary":["vegetarian"],"spice_level":"mild","prep_minutes":15}`.
- `catalog_variants`: one `Regular` — price 9.50, compare_at 11.00 (discount shown to customer).
- `catalog_modifier_groups`:
  - `Size` (single, required): Small −2.00, Regular 0.00 (default), Large +4.00
  - `Crust` (single, required): Thin +0.00, Stuffed +2.00
  - `Extra toppings` (multiple, max 4): Extra cheese +1.00, Pepperoni +1.50, Olives +0.75
- "86'd" / unavailable = `status='archived'` (or variant `is_active=false`);
  bot answers come from the live row, never from cached text.

### 4.4 Aggregate write payload (POST/PATCH `/api/v1/catalog/items`)

```json
{
  "item_type": "product",
  "name": "Margherita Pizza",
  "category_id": "…",
  "short_description": "Stone-baked with fresh mozzarella and basil.",
  "description": "Our classic Margherita …",
  "currency": "PKR",
  "status": "active",
  "taxable": true,
  "track_inventory": false,
  "requires_shipping": false,
  "tags": ["vegetarian"],
  "attributes": {
    "calories": 780,
    "allergens": ["gluten", "dairy"],
    "dietary": ["vegetarian"],
    "prep_minutes": 15
  },
  "variants": [
    { "title": "Regular", "price": 950, "compare_at_price": 1100, "is_default": true }
  ],
  "modifier_groups": [
    {
      "name": "Size",
      "selection_type": "single",
      "is_required": true,
      "min_select": 1,
      "max_select": 1,
      "options": [
        { "name": "Small", "price_delta": -200 },
        { "name": "Regular", "price_delta": 0, "is_default": true },
        { "name": "Large", "price_delta": 400 }
      ]
    }
  ],
  "images": [
    { "url": "https://…", "storage_path": "catalog/<tenant>/items/<item>/<uuid>.jpg",
      "alt_text": "Margherita pizza", "position": 0, "is_primary": true }
  ]
}
```

---

## 5. Images & Supabase Storage

- Allowed: `jpg, jpeg, png, gif, webp`; max 10 MB — reuse `MediaConfig`
  (`MEDIA_ALLOWED_EXTENSIONS`, `MEDIA_MAX_FILE_SIZE`). Validate extension,
  MIME type, and magic bytes/size on the server; never trust the client MIME.
- Bucket: catalog images are public-facing marketing assets, so a **public-read**
  bucket is recommended (`catalog-images`). Resolution order for the bucket name:
  `CATALOG_STORAGE_BUCKET` → `SUPABASE_STORAGE_BUCKET`. Reuse
  `SUPABASE_URL` / `SUPABASE_SECRET_KEY`.
- Paths:
  - item: `catalog/{tenant_id}/items/{item_id}/{uuid}.{ext}`
  - variant: `catalog/{tenant_id}/items/{item_id}/variants/{variant_id}/{uuid}.{ext}`
  - unattached upload (no `item_id` form field): `catalog/{tenant_id}/uploads/{uuid}.{ext}`
- Adapter: `backend/services/catalog/src/adapters/supabase_storage.py` — upload,
  delete, public URL builder. Services never import the Supabase SDK directly
  (backend rule). Server-side uploads/deletes use the service-role key only in
  the adapter.
- `catalog_item_images.url` stores the resolved URL the frontend/RAG uses;
  `storage_path` keeps the key for deletion/re-signing. `alt_text` is required
  in the UI when possible — it feeds accessibility and RAG text.
- Upload flow: `POST /api/v1/catalog/images` (multipart) → validates → uploads
  → returns `{url, storage_path, mime_type, size_bytes, width, height, checksum_sha256}`.
  The item create/PATCH payload then references the image in `images[]`.
- Orphan objects (uploaded but never attached) are acceptable for v1; a cleanup
  sweep can be added later.
- Env vars in `backend/env.development` (already present: `SUPABASE_URL`,
  `SUPABASE_SECRET_KEY`, `SUPABASE_STORAGE_BUCKET`, `MEDIA_*`). Add:
  `CATALOG_STORAGE_BUCKET=catalog-images` and create the bucket in Supabase
  (public read, or private if signed URLs are preferred later — the API returns
  `url` so switching to signed URLs is a service change only).
- **Never commit secrets**; env values stay in `backend/env.*` (gitignored).

---

## 6. API contract

Mounted in-process on the gateway: `backend/api_gateway/src/routes/catalog.py`
re-exports `backend/services/catalog/src/api/routers.py`; registered in
`backend/api_gateway/src/main.py` (plus `"catalog": "operational"` in
`/api/v1/status`). Mounted routers line updated.

Auth: every route uses `get_current_user`; tenant resolved from the JWT
(`tenant_id` claim present, superadmin rejected with
`ErrorCode.INSUFFICIENT_PERMISSIONS`). Writes additionally use
`require_role(UserRole.ADMIN)`.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/catalog/items` | Filters: `item_type`, `status`, `category_id`, `q`, `is_featured`, `in_stock`; keyset cursor paging (`cursor`, `limit` default 50 max 200) returning `items[]` + `next_cursor` |
| POST | `/api/v1/catalog/items` | Aggregate create (item + nested variants/options/images/modifier_groups) in one transaction → 201 full aggregate |
| GET | `/api/v1/catalog/items/{item_id}` | Full aggregate: item + options + variants + images + modifier_groups, with derived `price_min`/`price_max` |
| PATCH | `/api/v1/catalog/items/{item_id}` | Aggregate patch; nested lists replace when present (§3.3) |
| DELETE | `/api/v1/catalog/items/{item_id}` | Hard delete + cascade; best-effort storage cleanup |
| GET | `/api/v1/catalog/categories` | Flat list ordered by `(parent_id, position, lower(name))` |
| POST | `/api/v1/catalog/categories` | Create |
| PATCH | `/api/v1/catalog/categories/{category_id}` | Rename / re-parent / reorder / activation |
| DELETE | `/api/v1/catalog/categories/{category_id}` | Refused (409) when children exist |
| POST | `/api/v1/catalog/images` | Multipart upload → image metadata |
| GET | `/api/v1/catalog/search` | Bot/retrieval entry point: `q`, `item_type`, `category_id`, `in_stock`, `include_archived` (default false). FTS (`search_tsv`) + trigram ranking; returns active/draft items (archived excluded unless asked) with variants and modifiers for price/availability |

Response rules:
- List/detail items include `price_min`, `price_max`, `currency`, `variant_count`,
  `has_discount` (derived), never computed columns stored in DB.
- Errors use the existing `HUPlatformException` envelope
  (`RESOURCE_NOT_FOUND` → 404, `RESOURCE_ALREADY_EXISTS` → 409,
  `ValidationException` → 400).
- Services follow the existing raw-SQL + `get_db_connection()` +
  `with_connection_retry` pattern of `source_service.py`, writes commit inside
  the service, routers stay thin.

---

## 7. RAG / Chatbot / Voice-bot plan

### 7.1 Now (migration `0006`)

- `catalog_items.search_tsv` (generated, GIN) + trigram name index.
- `GET /api/v1/catalog/search` — keyword retrieval over active items
  including variants, modifiers, tags and attributes in the response.
- No external dependency, no embeddings yet.

### 7.2 pgvector extension (run once, now)

Run in Supabase SQL Editor (or psql). This only installs the extension; no
tables are created by it.

```sql
-- 1. Install pgvector into Supabase's dedicated extensions schema
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- 2. Verify it is installed
SELECT e.extname, n.nspname AS schema, e.extversion
FROM pg_extension e
JOIN pg_namespace n ON n.oid = e.extnamespace
WHERE e.extname = 'vector';
```

Notes:
- Supabase also lists `vector` under Dashboard → Database → Extensions.
- Supabase's default `search_path` includes `extensions`, so the `vector`
  type resolves unqualified; in migrations qualify it as `extensions.vector`.
- The `0008_catalog_rag` migration should be written so it does not fail if the
  extension is missing: fail with a clear message telling the operator to run
  the SQL above (or run `CREATE EXTENSION IF NOT EXISTS` itself before the table).

### 7.3 Later (migration `0008_catalog_rag`, when the chatbot is wired)

Planned table (not created yet — do not add it before the embedding pipeline
exists):

```sql
CREATE TABLE catalog_rag_chunks (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    item_id         uuid NOT NULL REFERENCES catalog_items(id) ON DELETE CASCADE,
    variant_id      uuid NULL REFERENCES catalog_variants(id) ON DELETE CASCADE,
    chunk_index     int  NOT NULL,
    content         text NOT NULL,
    content_hash    char(64) NOT NULL,
    token_count     int  NULL,
    embedding_model varchar(100) NULL,
    embedding       extensions.vector(1536) NULL,
    is_current      boolean NOT NULL DEFAULT true,
    embedded_at     timestamptz NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (item_id, variant_id, chunk_index, content_hash)
);
CREATE INDEX ix_catalog_rag_chunks_embedding
    ON catalog_rag_chunks USING hnsw (embedding extensions.vector_cosine_ops);
CREATE INDEX ix_catalog_rag_chunks_tenant_current
    ON catalog_rag_chunks (tenant_id, item_id) WHERE is_current;
```

- Vector dimension (1536 here) must match the embedding model chosen at wiring
  time — change it in the migration before applying, never after.
- Same RLS/trigger pattern as the other catalog tables.
- On item/variant/modifier/image change: service sets the item's chunks
  `is_current = false` (or enqueues an event); a worker regenerates chunks and
  embeds only rows whose `content_hash` changed. Deleting an item cascades its
  chunks.

### 7.4 Chunk rendering (deterministic text)

One chunk per item core, one per variant (variant_id set), optionally one per
modifier group. The renderer must be deterministic and include currency.

```
Service: Personal Tax Return
Category: Tax Services > Self Assessment
Summary: Self assessment filing for salaried and self-employed clients.
Description: …
Options:
- Standard (60 min) — PKR 120.00
- Self-Employed (90 min) — PKR 220.00 (90 min)
Add-ons: Same-day filing (+PKR 40.00), Document review (+PKR 25.00)
Attributes: turnaround_days=3; documents_needed=P60, ID; location=remote
```

### 7.5 Bot retrieval contract (chatbot + voice bot)

- **Semantic retrieval is for discovery/ranking only.** Any price, variant,
  modifier total, stock or availability spoken or shown to a customer must come
  from a live `GET /api/v1/catalog/items/{id}` or `/catalog/search` call — never
  from an embedding chunk.
- Bot tools (added with the chatbot integration, not in `0006`):
  - `catalog.search(query, filters)` → candidate items (semantic when chunks
    exist, FTS otherwise).
  - `catalog.get_item(item_id)` → authoritative live price/stock/options.
  - `catalog.quote(item_id, variant_id, modifier_option_ids[])` → server-computed
    total (future).
- Tenant binding: the bot's `tenant_id` comes from its configuration, never from
  the user's text; every query is tenant-scoped.
- Archived items, inactive variants and inactive modifier options are excluded
  from bot answers unless explicitly requested.
- Voice specifics: prefer short single-price answers, spell out currency
  ("4,200 Pakistani rupees"), never invent discounts; if the quote is null say
  "price on request" instead of guessing.
- Follow the LLM rules in `backend/.cursor/rules/backend.mdc` (vendor SDKs
  behind adapters, token budget, no PII in prompts, inject catalog context as a
  scope guard).

---

## 8. Frontend implementation (`frontend/src/features/catalog/`)

- Core modules: `types.ts` (domain DTOs, aggregate payload, editor drafts),
  `constants.ts` (enum options, attribute hints, image limits), `helpers.ts`
  (draft keys, money formatting, attribute rows, category tree helpers),
  `draftMappers.ts` (item ↔ editor draft mapping; variant option values are
  keyed by option draft uid while editing and mapped to option names on save),
  `payload.ts` (`ItemFormValues` + aggregate payload builder whose validation
  mirrors the backend invariants), `api.ts` (transport + Decimal normalizers),
  `hooks.ts` (TanStack Query keys, queries, mutations).
- `components/CatalogPanel.tsx` — Products & Services tab panel: info alert,
  FilterBar with 300ms debounced search, All/Products/Services Segmented filter,
  status filter (Draft/Active/Archived; Archived opts into `include_archived`),
  category filter, Categories button and an admin **Add Product / Service**
  Dropdown (Add product / Add service). Table columns: Item (name, slug, brand,
  Featured tag), Type, Category path, Price range with variant count/discount,
  Status, Updated, admin Edit/Delete. Cursor pagination via a cursor stack
  (`limit` default 10).
- `components/ItemFormDrawer.tsx` — create/edit drawer (960px) with five tabs:
  Basics (type Segmented, status, name, category, brand, tags, descriptions,
  featured); Pricing & variants (currency PKR default / USD / GBP / SAR / AED,
  taxable, tax % stored as a fraction, options + variants editor); Images
  (upload or URL, alt text, variant scope, primary, order); Modifiers;
  Details & settings (inventory/shipping/digital/bookable flags, duration,
  buffer, location, deposit amount + cancellation policy, industry attributes
  key/value editor with type-aware product/service hints). Type-aware defaults:
  product → `track_inventory` + `requires_shipping` on; service →
  `requires_shipping` forced off, `is_bookable` on, location `on_site`.
- Editors: `VariantsEditor.tsx` (up to 3 options, option-value matrix
  generator, per-variant title/SKU/barcode/price/compare-at/cost/stock/weight/
  duration/attributes/default/active), `ImagesEditor.tsx` (uploads straight to
  `POST /catalog/images`), `ModifierGroupsEditor.tsx` (single/multiple select,
  required/min/max, per-option price delta/default/active),
  `KeyValueEditor.tsx` (typed text/number/boolean/list attributes).
- `components/CategoryManagerDrawer.tsx` — category tree (indented, inactive
  tag, image) with admin add child / edit / delete; editor modal covers name,
  parent (self and descendants excluded), description, image URL, sort order
  and active flag.
- Settings tab: `frontend/src/features/settings/pages/SettingsPage.tsx` adds
  `key: 'catalog'`, label **Products & Services**, visible only to
  non-superadmin (same guard as stages/sources/tags); `?tab=catalog` supported.
- Wire plumbing: `lib/api/endpoints.ts` has a `catalog` group, `lib/api/http.ts`
  adds `http.upload` for multipart image uploads, and `lib/api/transform.ts`
  keeps `attributes` / `option_values` / `optionValues` maps opaque so domain
  keys (option names, attribute keys) are never re-cased.

---

## 9. Industry extension playbook & pre-planned future joints

1. **New industry-specific field** → put it in `attributes jsonb` first
   (zero migration). Promote to a real column only when it must be filtered or
   validated server-side; then add a migration (`0008+`), update the contracts
   model, and update this document.
2. **Leads ↔ catalog (future)**: a `lead_items` join table
   (`lead_id`, `item_id`, `variant_id`, `modifier_option_ids`, `quantity`,
   `unit_price_snapshot`, `currency_snapshot`) — snapshot prices so later price
   edits don't rewrite history. When it exists, **hard delete of referenced
   items must be blocked** (archive instead) and `DELETE /items/{id}` must check
   references first.
3. **Orders / bookings (future)**: same snapshot rule; stock decrements via an
   inventory-movement table rather than direct `stock_quantity` edits.
4. **Discounts / promo codes (future)**: separate `catalog_discounts` table;
   today discount = `price` vs `compare_at_price` only.
5. **Multi-currency display (future)**: item currency stays single; conversion
   is a display concern (no FX columns).
6. **Restaurant reservations / service booking (future)**: reuse `is_bookable`,
   `duration_minutes`, `buffer_minutes`; a `bookings` table references variants.
7. **Bot bindings (future)**: `catalog_rag_chunks` (0008) + the bot tool
   contract in §7.5. Never let a bot bypass `/catalog/search` + live item fetch.

---

## 10. Conventions checklist for this feature

Repo joints to touch (mirrors stages/sources/tags):

1. `backend/libs/db/migrations/versions/0006_catalog.py` (revises `0005_lead_tags`)
   — enums, 7 tables, `tenants.default_currency`, indexes (incl. pg_trgm block),
   `catalog_tags_text(text[])` immutable helper, `set_updated_at()` triggers,
   RLS DO-block. Downgrade drops tables, the helper function and enum
   types in reverse order, and drops `tenants.default_currency` + its CHECK.
2. `backend/libs/contracts/models/catalog.py` — ORM models mirroring the
   migration 1:1, `*_PUBLIC_COLUMNS` constants, serializers, `SUPPORTED_CURRENCIES`.
3. Import every new ORM module in `backend/libs/db/migrations/env.py`
   so `alembic check` stays clean.
4. `backend/services/catalog/src/` — `api/{__init__.py,routers.py,schemas.py}`,
   `services/{__init__.py,catalog_service.py,search.py}`, `adapters/supabase_storage.py`,
   plus empty `src/__init__.py` files.
5. `backend/api_gateway/src/routes/catalog.py` (thin re-export) +
   `app.include_router(catalog_router)` + `/api/v1/status` service list +
   mounted-routers log line in `backend/api_gateway/src/main.py`.
6. `frontend/src/features/catalog/*` + Settings tab in `SettingsPage.tsx`.
7. Tests under `backend/tests/unit/services/catalog/` — slug generation, variant
   default/options invariants, replace semantics, price derivation, modifier
   validation, currency CHECK, cross-tenant 404.
8. Apply migration with `backend/scripts/run_migration.ps1` (see env file
   notes in repo memory) — never edit an applied revision in place.
9. Numbering guard: `0007` is used by `0007_catalog_image_primary_scope`;
   `0008` is **reserved** for `catalog_rag_chunks`; next free number after that
   is `0009`.

---

## 11. One-line summary

Unified tenant-scoped catalog (`catalog_items` + categories + options +
variants + images + modifier groups), PKR default currency with
PKR/USD/GBP/SAR/AED allowed, hard delete with archive as the soft path,
Supabase Storage images, FTS search now, pgvector installed now and chunks +
embeddings implemented with the chatbot later. This file is the contract —
keep it updated with any schema or behavior change.
