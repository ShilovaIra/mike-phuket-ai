# Knowledge-base-first RAG

Mike selects recommendation sources on the server. The Telegram bot, Mini App, and guest chat share `rag.mike_service.MikeService`.

## Source order

1. Visible knowledge-base records
2. Visible catalogue places that are not already in the knowledge base
3. Google Places, only when internal retrieval is insufficient and the Places key is configured
4. General model knowledge for non-recommendation questions

Visibility matches the public catalogue: an active place is recommendable only when its partner or advertiser is also active. Standalone partners and advertisers must be active. Retrieval re-checks live rows, so a stale embedding cannot revive a hidden record.

The current user message sets intent and category. Earlier turns are used only for an ambiguous follow-up. Real-estate lead instructions are added only for an explicit residential housing request. Jobs, hotel booking, commercial property, and other unsupported requests are classified as `out_of_scope` and get a predefined reply without retrieval, Google search, or lead collection. A hotel name used as a landmark, or a cafe for remote work, stays a place recommendation. If the model returns no validated recommendations, the server does not append other catalogue places.

## PostgreSQL and pgvector

Local and CI need PostgreSQL 16 with pgvector.

- CI uses `pgvector/pgvector:pg16`.
- Local Docker should keep Alpine so existing `postgres:16-alpine` volumes stay compatible. Build:

```bash
docker build -t mike-phuket-postgres:16 ./postgres
```

Then set `POSTGRES_IMAGE=mike-phuket-postgres:16` in the local `.env` and recreate the `db` container. Do not switch an Alpine volume to the Debian `pgvector/pgvector:pg16` image.

`db/schema.sql` creates `search_documents` and attempts `CREATE EXTENSION vector`. If the extension is missing, the app keeps running and uses lexical retrieval.

Staging and production still default to `postgres:16-alpine` until an approved image change. Confirm the live environment before enabling the extension there. Image rollback does not restore Postgres.

## Embeddings

- Model: `EMBEDDING_MODEL` (default `text-embedding-3-small`)
- Dimensions: `EMBEDDING_DIMENSIONS` (default `1536`)
- Tests mock OpenAI; `OPENAI_API_KEY=test` disables live embedding calls

## Backfill

```bash
python scripts/reindex_knowledge_base.py
```

The script upserts documents, skips unchanged hashes, and records embedding failures without deleting source rows. Re-run it to retry failed rows. Admin operators can also use **Обновить индекс** on the knowledge-base page.

To rebuild after an embedding-model change, set the new model and dimensions, then re-run the script. Old vectors are replaced when the content hash or model refresh marks the row pending.

## Fallback and rollback

If pgvector or embeddings are unavailable, retrieval uses lexical matching over live visible records. The full knowledge base is no longer injected into every prompt.

To roll back the feature, deploy the previous app image. Leave additive `search_documents` rows in place; the previous image ignores them. Do not drop the table during an automatic production rollback.

## Staging / production

Do not change the Droplet Postgres image or run a production migration without explicit approval. Required later steps:

1. Confirm the live Postgres image and whether `CREATE EXTENSION vector` is allowed
2. If using container Postgres, replace `postgres:16-alpine` with the Alpine pgvector image built from `postgres/Dockerfile`
3. Recreate only the `db` container against the existing volume
4. Deploy the app, then run the backfill
5. Keep lexical fallback until the index is populated
