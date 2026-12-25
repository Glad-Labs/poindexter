# Poindexter Database Schema

Poindexter runs on PostgreSQL 16 with the pgvector extension, through
asyncpg. There is no ORM: queries are hand-written SQL.

**The schema's source of truth is the migrations, not this page.** They live
in `src/cofounder_agent/poindexter/services/migrations/`: a squashed
`0000_baseline.py` (with `0000_baseline.schema.sql` and
`0000_baseline.seeds.sql`, last re-rolled by the Phase G squash on
2026-07-11) plus the timestamped migrations added since. See
[migrations](../operations/migrations.md). To see a table as it is on your
install:

```bash
docker exec -it poindexter-postgres-local psql -U poindexter -d poindexter_brain -c '\d pipeline_tasks'
```

This page is a map: what the tables are for, and the real columns of the
handful you will query most. Column lists were read from the reference
install on 2026-12-23.

> Before 2026-12-23 this page showed five `CREATE TABLE` statements written
> by hand. Nineteen of the columns in them did not exist (`pipeline_tasks.title`,
> `posts.category`, `users.password_hash`, …) and most real columns were
> missing.

---

## Database modules

Application code reaches the database through
`services/database_service.py::DatabaseService`, which delegates to
per-domain modules in the same directory: `tasks_db.py`, `content_db.py`,
`users_db.py`, `admin_db.py`, `writing_style_db.py`, `embeddings_db.py`,
`pipeline_db.py`, `qa_gates_db.py` and `publishing_adapters_db.py`. See
[`../reference/services.md`](../reference/services) for what each does.

---

## The tables, by area

114 tables and 8 views on the reference install. A name in _italics_ is a view.

**Content and publishing.** `posts`, `post_tags`, `post_content_types`, `post_performance`, `published_post_edit_metrics`, `content_revisions`, `categories`, `tags`, `authors`, `quality_evaluations`, `fact_overrides`, `content_validator_rules`, `seo_opportunities`, `pipeline_distributions`

**Pipeline.** `pipeline_tasks`, _`content_tasks`_, _`pipeline_tasks_view`_, `pipeline_versions`, `pipeline_templates`, `pipeline_atoms`, `pipeline_gate_history`, `task_status_history`, `task_failure_alerts`, `atom_runs`, `approval_queue`, `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`, `orchestrator_training_data`, `creative_drafts`

**Topics and niches.** `niches`, `niche_goals`, `niche_sources`, `topic_pool`, `topic_batches`, `topic_candidates`, `internal_topic_candidates`, `discovery_runs`, `entity_demand_cache`

**Media and distribution.** `media_assets`, `media_approvals`, `social_post_drafts`, `community_post_drafts`, `subreddit_profiles`, `newsletter_subscribers`, `campaign_email_logs`, `subscriber_events`, `affiliate_links`, `affiliate_link_keywords`, `affiliate_link_clicks`, _`affiliate_link_clicks_human`_, `pro_subscriptions`, `revenue_events`, `financial_entries`

**Configuration and plugins.** `app_settings`, `app_state`, `external_taps`, `tap_run_state`, `retention_policies`, `webhook_endpoints`, `webhook_events`, `publishing_adapters`, `qa_gates`, `alert_rules`, `remediation_rules`, `object_stores` (unused; storage is configured by the `storage_*` settings), `skill_catalog`, `job_run_state`, `capability_registry`, `agent_permissions`

**Memory and knowledge.** `embeddings`, `knowledge_edges`, `brain_knowledge`, `brain_decisions`, `brain_decision_summaries`, `decision_log`, `writing_samples`, `operator_notes`

**Observability and cost.** `audit_log`, `audit_log_summaries`, `cost_logs`, `electricity_costs`, `alert_events`, `alert_actions`, `alert_dedup_state`, `alert_log`, `page_views`, _`page_views_human`_, `external_metrics`, _`gsc_page_daily`_, `model_performance`, `routing_outcomes`, `capability_outcomes`, _`lab_outcomes_v1`_, `experiments`, `experiment_variants`, _`experiment_variant_scorecard_v1`_, `benchmark_results`, `bench_run_results`, `gpu_metrics`, `gpu_metrics_hourly`, `gpu_queue`, `gpu_lease_stats`, `gpu_task_sessions`, `sensor_samples`, `sensor_samples_hourly`, _`sensor_samples_unified`_, `clock_skew_samples`, `live_activity`, `service_restart_requests`

**Auth, chat and bookkeeping.** `users`, `oauth_clients`, `oauth_authorization_codes`, `jwt_blocklist`, `chat_conversations`, `chat_messages`, `chat_plans`, `chat_approvals`, `chat_task_links`, `schema_migrations`, `module_schema_migrations`

---

## Key tables

### `pipeline_tasks`

The content task queue. The Prefect flow (`services/flows/content_generation.py`) claims `pending` rows; `template_slug` picks the graph to run (`canonical_blog`, `dev_diary`, `news_short`, …). `content_tasks` and `pipeline_tasks_view` are views over it. `started_at` and `completed_at` are stamped by a trigger, not by application code.

| Column                            | Type                     | Nullable |
| --------------------------------- | ------------------------ | -------- |
| `id`                              | integer                  | no       |
| `task_id`                         | character varying        | no       |
| `task_type`                       | character varying        | no       |
| `topic`                           | character varying        | no       |
| `status`                          | character varying        | no       |
| `stage`                           | character varying        | no       |
| `site_id`                         | uuid                     | yes      |
| `style`                           | character varying        | yes      |
| `tone`                            | character varying        | yes      |
| `target_length`                   | integer                  | yes      |
| `primary_keyword`                 | character varying        | yes      |
| `target_audience`                 | character varying        | yes      |
| `percentage`                      | integer                  | yes      |
| `message`                         | text                     | yes      |
| `model_used`                      | character varying        | yes      |
| `error_message`                   | text                     | yes      |
| `created_at`                      | timestamp with time zone | no       |
| `updated_at`                      | timestamp with time zone | no       |
| `started_at`                      | timestamp with time zone | yes      |
| `completed_at`                    | timestamp with time zone | yes      |
| `seed_url`                        | text                     | yes      |
| `awaiting_gate`                   | character varying        | yes      |
| `gate_artifact`                   | jsonb                    | no       |
| `gate_paused_at`                  | timestamp with time zone | yes      |
| `niche_slug`                      | text                     | yes      |
| `topic_batch_id`                  | uuid                     | yes      |
| `template_slug`                   | text                     | yes      |
| `auto_cancelled_at`               | timestamp with time zone | yes      |
| `retry_count`                     | integer                  | no       |
| `media_pipeline_dispatched_at`    | timestamp with time zone | yes      |
| `podcast_dispatched_at`           | timestamp with time zone | yes      |
| `media_pipeline_redispatch_count` | integer                  | no       |
| `last_progress_at`                | timestamp with time zone | yes      |
| `regen_images_attempts`           | integer                  | no       |
| `regen_images_pending`            | boolean                  | no       |
| `regen_text_attempts`             | integer                  | no       |
| `regen_text_pending`              | boolean                  | no       |
| `podcast_redispatch_count`        | integer                  | no       |
| `trace_context`                   | jsonb                    | yes      |
| `media_pipeline_cap_reset_at`     | timestamp with time zone | yes      |
| `media_pipeline_unclaim_count`    | integer                  | no       |
| `media_pipeline_cap_reset_count`  | integer                  | no       |
| `content_flow_run_id`             | text                     | yes      |

### `posts`

Published posts and drafts awaiting approval. `metadata->>'pipeline_task_id'` is the link back to the task that produced a post.

| Column                | Type                     | Nullable |
| --------------------- | ------------------------ | -------- |
| `id`                  | uuid                     | no       |
| `title`               | text                     | yes      |
| `slug`                | character varying        | yes      |
| `status`              | character varying        | yes      |
| `category_id`         | uuid                     | yes      |
| `view_count`          | integer                  | yes      |
| `published_at`        | timestamp with time zone | yes      |
| `created_at`          | timestamp with time zone | yes      |
| `updated_at`          | timestamp with time zone | yes      |
| `site_id`             | uuid                     | yes      |
| `seo_description`     | character varying        | yes      |
| `seo_keywords`        | character varying        | yes      |
| `cover_image_url`     | character varying        | yes      |
| `created_by`          | character varying        | yes      |
| `updated_by`          | character varying        | yes      |
| `content`             | text                     | yes      |
| `excerpt`             | text                     | yes      |
| `seo_title`           | character varying        | yes      |
| `featured_image_url`  | character varying        | yes      |
| `featured_image_data` | jsonb                    | yes      |
| `metadata`            | jsonb                    | yes      |
| `author`              | character varying        | yes      |
| `reading_time`        | integer                  | yes      |
| `word_count`          | integer                  | yes      |
| `author_id`           | uuid                     | yes      |
| `tag_ids`             | ARRAY                    | yes      |
| `preview_token`       | text                     | yes      |
| `distributed_at`      | timestamp with time zone | yes      |
| `awaiting_gate`       | character varying        | yes      |
| `gate_artifact`       | jsonb                    | no       |
| `gate_paused_at`      | timestamp with time zone | yes      |
| `media_to_generate`   | ARRAY                    | no       |
| `cli_idempotency_key` | text                     | yes      |
| `video_shot_list`     | jsonb                    | yes      |

### `app_settings`

All runtime configuration. `is_secret` rows are encrypted and are read with `get_secret`, never from the settings cache.

| Column          | Type                     | Nullable |
| --------------- | ------------------------ | -------- |
| `id`            | integer                  | no       |
| `key`           | character varying        | no       |
| `value`         | text                     | no       |
| `category`      | character varying        | yes      |
| `description`   | text                     | yes      |
| `is_secret`     | boolean                  | yes      |
| `created_at`    | timestamp with time zone | yes      |
| `updated_at`    | timestamp with time zone | yes      |
| `is_active`     | boolean                  | no       |
| `owner`         | text                     | yes      |
| `value_type`    | text                     | yes      |
| `deprecated`    | boolean                  | no       |
| `superseded_by` | text                     | yes      |
| `last_read_at`  | timestamp with time zone | yes      |

### `audit_log`

The historical record: pipeline transitions, QA verdicts, findings and job runs. The time column is `timestamp`.

| Column       | Type                     | Nullable |
| ------------ | ------------------------ | -------- |
| `id`         | bigint                   | no       |
| `timestamp`  | timestamp with time zone | yes      |
| `event_type` | character varying        | no       |
| `source`     | text                     | no       |
| `task_id`    | character varying        | yes      |
| `details`    | jsonb                    | yes      |
| `severity`   | character varying        | yes      |

### `embeddings`

pgvector storage for semantic search, keyed by `(source_table, source_id)`. `chunk_text` is what retrieval reads; `text_preview` is a short display slice.

| Column            | Type                     | Nullable |
| ----------------- | ------------------------ | -------- |
| `id`              | bigint                   | no       |
| `source_table`    | character varying        | no       |
| `source_id`       | character varying        | no       |
| `content_hash`    | character varying        | no       |
| `chunk_index`     | integer                  | yes      |
| `text_preview`    | character varying        | no       |
| `embedding_model` | character varying        | no       |
| `embedding`       | USER-DEFINED             | no       |
| `metadata`        | jsonb                    | yes      |
| `created_at`      | timestamp with time zone | yes      |
| `updated_at`      | timestamp with time zone | yes      |
| `writer`          | character varying        | yes      |
| `origin_path`     | text                     | yes      |
| `is_summary`      | boolean                  | no       |
| `chunk_text`      | text                     | yes      |
| `text_search`     | tsvector                 | yes      |

---

## API

The HTTP routes over these tables are documented in the
[API reference](../api/index). The OpenAPI document is served at
`/api/openapi.json` on a development worker; a production worker does not
serve it.

---

**Maintainer:** Poindexter is built and maintained by Glad Labs LLC.
For questions, open an issue on the [public repo](https://github.com/Glad-Labs/poindexter).
