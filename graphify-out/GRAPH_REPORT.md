# Graph Report - Default Project  (2026-11-28)

## Corpus Check
- Corpus is ~18,975 words - fits in a single context window. You may not need a graph.

## Summary
- 651 nodes · 1330 edges · 35 communities (23 shown, 12 thin omitted)
- Extraction: 95% EXTRACTED · 5% INFERRED · 0% AMBIGUOUS · INFERRED: 69 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Backend Core Persistence
- Chat API Model
- Connection API
- Schema Indexing
- LLM Providers
- Security Secrets
- FAISS Retrieval
- Embeddings Logging
- SQL Validation Management
- Intent Routing
- Frontend Build Setup
- TypeScript Configuration
- Frontend Chat App
- MySQL Execution
- Architecture Documentation
- Frontend Dependencies
- Application Settings Schemas
- Node TypeScript Settings
- Frontend Tests
- Chat UI Components
- Frontend Runtime Dependencies
- Frontend Scripts
- Message Rendering Utilities
- Database Migrations
- Backend Package
- Model Package
- Schema Package
- Chat Package
- Database Package
- LLM Package
- Security Package
- Frontend Entry Points

## God Nodes (most connected - your core abstractions)
1. `ConnectionService` - 32 edges
2. `FaissIndexService` - 30 edges
3. `ChatPipeline` - 29 edges
4. `DatabaseManager` - 28 edges
5. `get_settings()` - 25 edges
6. `MySQLExecutionService` - 22 edges
7. `EmbeddingService` - 21 edges
8. `ConfirmationService` - 20 edges
9. `LLMProvider` - 18 edges
10. `route()` - 17 edges

## Surprising Connections (you probably didn't know these)
- `test_valid_identifier()` --uses--> `DatabaseManager`  [INFERRED]
  backend/app/tests/test_validation.py → backend/app/services/database/manager.py
- `FastAPI Backend` --references--> `FastAPI Package`  [EXTRACTED]
  README.md → backend/requirements.txt
- `FastAPI Backend` --references--> `SQLAlchemy Package`  [EXTRACTED]
  README.md → backend/requirements.txt
- `chat_confirm()` --uses--> `ConfirmationToken`  [INFERRED]
  backend/app/api/chat.py → backend/app/models/confirmation.py
- `chat_confirm()` --uses--> `ConnectionService`  [INFERRED]
  backend/app/api/chat.py → backend/app/services/connection.py

## Import Cycles
- None detected.

## Communities (35 total, 12 thin omitted)

### Community 0 - "Backend Core Persistence"
Cohesion: 0.05
Nodes (65): app_core_config, app_core_logging, app_core_security, app_db_base, app_db_session, app_services_connection, app_services_database_execution, app_services_embeddings (+57 more)

### Community 1 - "Chat API Model"
Cohesion: 0.06
Nodes (46): app_services_llm_kaggle_qwen, app_services_llm_mock, _build_pipeline(), chat_confirm(), chat_query(), embedding_status(), get, post (+38 more)

### Community 2 - "Connection API"
Cohesion: 0.06
Nodes (30): list_connections(), list_databases(), get, post, Session, Read-only connection endpoints for UI context. Connection registration itself…, Test a MySQL connection without saving credentials., register_connection() (+22 more)

### Community 3 - "Schema Indexing"
Cohesion: 0.06
Nodes (26): app_services_chat_pipeline, app_services_database_schema, app_services_retrieval, Extract schema, embed, build/replace FAISS index; update metadata., column_to_text(), ColumnInfo, extract_schema(), Engine (+18 more)

### Community 4 - "LLM Providers"
Cohesion: 0.06
Nodes (28): app_services_llm, _get_llm(), _is_transient_status(), KaggleQwenProvider, Exception, Kaggle-hosted Qwen3-8B-AWQ provider. The endpoint is expected to expose an…, MockLLMProvider, Deterministic stand-in for Qwen. Safe for offline development/tests. (+20 more)

### Community 5 - "Security Secrets"
Cohesion: 0.07
Nodes (40): get_protected_databases(), ConfirmationPayload, decrypt_secret(), encrypt_secret(), EncryptionError, generate_confirmation_token(), _get_fernet(), get_protected_databases() (+32 more)

### Community 6 - "FAISS Retrieval"
Cohesion: 0.12
Nodes (17): FaissIndexService, Remove all vectors for a scope (called before a rebuild)., Add vectors to the scope's index (append)., Replace the scope's index entirely (used for schema sync)., Search the scope's index. Returns (meta, score) sorted by relevance., Delete the persisted index and metadata for a scope., Return whether every stored vector was created by this embedding backend., VectorMeta (+9 more)

### Community 7 - "Embeddings Logging"
Cohesion: 0.09
Nodes (12): app_services_embeddings_bge, Application logging configuration. Never log passwords, API keys, confirmation…, EmbeddingService, Embedding service using a multilingual sentence-transformers model. When the…, Deterministic, stable pseudo-embedding for offline use., Embed a list of texts, returning vectors of length ``dimension``., Embedding service (multilingual sentence-transformers)., test_real_embedding_backend_uses_configured_model_and_normalized_vectors() (+4 more)

### Community 8 - "SQL Validation Management"
Cohesion: 0.13
Nodes (25): app_services_database_manager, app_services_database_validation, _extract_tables(), _iter_identifiers(), normalize_sql(), Exception, SQL validation and authorization. Model-generated SQL is untrusted. This layer…, Validate an arbitrary statement for management/DDL/DML policy. Used for schema-… (+17 more)

### Community 9 - "Intent Routing"
Cohesion: 0.13
Nodes (20): app_services_chat_intent, _extract_after_switch(), _extract_database(), IntentResult, Intent routing for chat messages. Routes database-management requests before…, Extract a database identifier from a message, if one is named., Extract a database name following 'switch', 'use', or 'change'., Classify a user message into an intent. ``llm_hint`` is an optional suggestion… (+12 more)

### Community 10 - "Frontend Build Setup"
Cohesion: 0.11
Nodes (17): name, private, type, version, autoprefixer, jsdom, ref_path, postcss (+9 more)

### Community 11 - "TypeScript Configuration"
Cohesion: 0.11
Nodes (18): compilerOptions, allowImportingTsExtensions, baseUrl, isolatedModules, jsx, lib, module, moduleResolution (+10 more)

### Community 12 - "Frontend Chat App"
Cohesion: 0.22
Nodes (14): PendingConfirmation, suggestions, api, ChatConfirmRequest, ChatConfirmResponse, ChatMessage, ChatQueryRequest, ChatQueryResponse (+6 more)

### Community 13 - "MySQL Execution"
Cohesion: 0.22
Nodes (6): Any, MySQLExecutionService, Engine, Execute a read-only SELECT and return rows + column names. Never used for…, Execute a DML/DDL statement. Returns affected row count., test_mysql_engine_url_preserves_special_characters_in_password()

### Community 14 - "Architecture Documentation"
Cohesion: 0.14
Nodes (14): FAISS CPU Package, Per-Database FAISS Schema Retrieval, FastAPI Backend, FastAPI Package, Local Mock LLM, Multilingual Sentence-Transformer Embeddings, MySQL Database, Natural Language Database Assistant (+6 more)

### Community 15 - "Frontend Dependencies"
Cohesion: 0.14
Nodes (14): devDependencies, autoprefixer, jsdom, postcss, tailwindcss, @testing-library/jest-dom, @testing-library/react, @testing-library/user-event (+6 more)

### Community 16 - "Application Settings Schemas"
Cohesion: 0.17
Nodes (11): Application configuration. All configuration is read from environment variables…, Application settings. Populated from environment variables. See…, Settings, HealthResponse, ModelStatusResponse, BaseModel, Health and status schemas., BaseSettings (+3 more)

### Community 17 - "Node TypeScript Settings"
Cohesion: 0.17
Nodes (11): compilerOptions, allowImportingTsExtensions, baseUrl, isolatedModules, module, moduleDetection, moduleResolution, noEmit (+3 more)

### Community 18 - "Frontend Tests"
Cohesion: 0.25
Nodes (6): App(), apiMocks, ref_react_dom_client, ref_testing_library_jest_dom_vitest, @testing-library/react, vitest

### Community 19 - "Chat UI Components"
Cohesion: 0.25
Nodes (6): Composer(), ComposerProps, ConfirmationDialog(), ConfirmationDialogProps, lucide-react, react

### Community 20 - "Frontend Runtime Dependencies"
Cohesion: 0.33
Nodes (6): dependencies, clsx, lucide-react, react, react-dom, tailwind-merge

### Community 21 - "Frontend Scripts"
Cohesion: 0.33
Nodes (6): scripts, build, dev, lint, preview, test

### Community 22 - "Message Rendering Utilities"
Cohesion: 0.47
Nodes (4): ChatMessage(), cn(), clsx, tailwind-merge

## Knowledge Gaps
- **84 isolated node(s):** `ConfirmationPayload`, `name`, `private`, `version`, `type` (+79 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 296 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **12 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `FaissIndexService` connect `FAISS Retrieval` to `Backend Core Persistence`, `Chat API Model`, `Schema Indexing`, `LLM Providers`, `Embeddings Logging`?**
  _High betweenness centrality (0.060) - this node is a cross-community bridge._
- **Why does `ConnectionService` connect `Connection API` to `Backend Core Persistence`, `Chat API Model`, `Security Secrets`, `Embeddings Logging`?**
  _High betweenness centrality (0.051) - this node is a cross-community bridge._
- **Why does `get_settings()` connect `Backend Core Persistence` to `Chat API Model`, `Connection API`, `LLM Providers`, `Security Secrets`, `Embeddings Logging`, `Application Settings Schemas`?**
  _High betweenness centrality (0.049) - this node is a cross-community bridge._
- **Are the 11 inferred relationships involving `ConnectionService` (e.g. with `chat_confirm()` and `list_connections()`) actually correct?**
  _`ConnectionService` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Are the 2 inferred relationships involving `FaissIndexService` (e.g. with `ChatPipeline` and `DatabaseManager`) actually correct?**
  _`FaissIndexService` has 2 INFERRED edges - model-reasoned connections that need verification._
- **Are the 14 inferred relationships involving `ChatPipeline` (e.g. with `Conversation` and `Message`) actually correct?**
  _`ChatPipeline` has 14 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `DatabaseManager` (e.g. with `chat_confirm()` and `on_startup()`) actually correct?**
  _`DatabaseManager` has 11 INFERRED edges - model-reasoned connections that need verification._