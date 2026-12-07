# BK-023 — Pré-análise Técnica de Testes Sistêmicos

**Convenções**
- `[E]`: verificado por leitura do código ou do Git nesta rodada.
- `[H]`: resultado histórico registrado no repositório. Nada foi reexecutado.
- `[I]`: inferência por leitura, sem execução.
- Os caminhos de teste são relativos a `backend/tests/`.
- Status: IMPL, EXEC, TECH-APPR, OP-VERIF, PARTIAL, UNVERIFIED e MISSING, conforme a §5 da missão.

---

# 1. Executive Summary

A infraestrutura existente é mais forte do que o enunciado permite presumir. Já há:
- PostgreSQL/pgvector real como banco padrão da suíte;
- worker Celery em **subprocesso separado** com Redis real (X-01);
- locks reais verificados por `pg_blocking_pids`;
- **Chrome real via CDP, sem npm**;
- página hospedeira em outra origem.

O que falta é a **junção** entre essas partes. Nenhum teste percorre upload → worker → pgvector → retrieval → geração → fontes:

| Prova existente                                                         | Onde a cadeia é cortada                                                                     |
| ----------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `test_observability_x01.py` (HTTP + Redis + subprocesso)                | A indexação de A **falha de propósito**. Os chunks de B são gravados, mas nunca consultados |
| `test_security_adversarial.py` (retrieval → provider, 3 canais, A/B)    | Chunks inseridos por ORM; embedding constante                                               |
| `test_f08_acceptance.py` e2e1 (3 canais, pgvector, Feedback, Analytics) | Chunks por ORM; `generate_text` substituído; **documentos de A e B idênticos**              |
| `widget-browser-smoke.mjs` (Chrome real)                                | `turns.answer_question` substituído; uma única instituição                                  |
| `test_broker_failure_preserves_upload`                                  | `.delay` substituído por `RuntimeError`                                                     |

**Achado mais importante (SY-01, `[I]`).** Kombu 5.6.2 usa `socket_timeout=None` e `socket_connect_timeout=None` no Redis, e o projeto não define `CELERY_BROKER_TRANSPORT_OPTIONS`. Um broker que aceita TCP e não responde tende a **bloquear indefinidamente** o upload e o `/process/`, depois do commit. O contrato documentado prevê falha de publicação absorvida e HTTP 201. Os testes atuais não podem detectar isso, porque substituem `.delay`. A confirmação exige execução.

**Recomendação: B — TARGETED TEST INFRASTRUCTURE REQUIRED.**
- Alternativa D (híbrida incremental), sem dependência nova e sem orquestrador.
- Cerca de 37 cenários finitos em 4 pacotes.
- Nenhuma alteração de produção prevista, salvo decisão sobre SY-01.

---

# 2. Git Baseline and Evidence Limitations

| Item                              | Valor `[E]`                                                               |
| --------------------------------- | ------------------------------------------------------------------------- |
| Worktree / branch                 | `clarus-bk022` / `feat/bk-022-observability`                              |
| HEAD                              | `2faf52f7c5e191f698fbf53442287574b2cb9055`                                |
| Working tree                      | Limpa no início e no fim                                                  |
| `origin/main` (ref local)         | `5a0cee0`, merge do PR #21 (BK-022)                                       |
| Árvore de HEAD e de `origin/main` | **Idênticas**: `6830471210da…`                                            |
| `main` local                      | `fcddd91`, **desatualizada** (anterior ao BK-021)                         |
| Épicos presentes                  | BK-021 (PR #20) e BK-022 (PR #21)                                         |
| EOL                               | Índice e worktree em LF nos arquivos amostrados, com `core.autocrlf=true` |

O BK-023 deve partir de `origin/main` (`5a0cee0`), **não** da `main` local.

**Último resultado global `[H]`** (`docs/bk-022-evidence/remediation-01/`):

| Suíte                    | Resultado                                                   | Duração |
| ------------------------ | ----------------------------------------------------------- | ------- |
| Global                   | 5039 passed, **1 failed**, 66 skipped, 4 deselected, exit 1 | 94 min  |
| `integration` (Redis)    | 4 passed                                                    | 108 s   |
| PostgreSQL especializado | 65 passed                                                   | 306 s   |
| JavaScript               | 224 passed                                                  | 1,2 s   |
| Mutações BK-022          | 14/14 detectadas                                            | 114 s   |

- A falha única é `test_C01_real_pg_dump_restore_keeps_authority_current`. Ela depende do contêiner fixo `clarus-bk012-postgres`, parado na ocasião, e foi reproduzida na baseline.
- O relatório BK-022 registra revisão independente "APPROVED WITH DOCUMENTED LIMITATIONS".
- A execução ocorreu sobre cópia LF, antes dos commits. A revisão relata gate de 351 testes em clone limpo.

**Limitações desta rodada**
- Nada foi executado.
- `gh` não está instalado: o estado do GitHub Actions é **UNVERIFIED**.
- O texto oficial do backlog BK-023 não foi encontrado no repositório. A fonte usada é a missão.
- Kombu e Celery foram lidos no venv do clone principal, com versões compatíveis com os pins.

---

# 3. Original BK-023 Requirements

T01–T11 e o critério "fluxos críticos comprovados funcionando como sistema integrado" ficam mantidos sem alteração.

**Contratos aprovados que delimitam os testes** (não são defeitos):

| Contrato                                                                                   | Fonte                                    |
| ------------------------------------------------------------------------------------------ | ---------------------------------------- |
| Publicação best-effort, sem outbox; recuperação via `/process/`                            | `docs/architecture/documents.md:271`     |
| READY sem chunks é estado aceito; recuperação via `index_documents`                        | idem, §Operational recovery              |
| Entrega at-least-once; no máximo 4 tentativas                                              | `docs/architecture/jobs.md`              |
| Turnos **sem** idempotência; intercalação USER/ASSISTANT permitida; USER sobrevive à falha | `docs/architecture/conversations.md:124` |
| Origin e CSP não autenticam a API                                                          | `docs/security.md`, `docs/widget.md`     |
| Cota institucional é aproximada sob concorrência                                           | `docs/security.md` (D-08)                |
| Iframe autenticado institucional está adiado                                               | `README.md`                              |
| Gates de Analytics fechados; writer v4 aposentado                                          | BK-019 F08                               |
| 123 fontes de produção fixadas por hash                                                    | `fixtures/bk022_capture_v1.json`         |

---

# 4. Existing Test Infrastructure Inventory
*(Artefato B)*

| Recurso                          | Implementação real                                                        | Arquivos                                                   | Serviços         | Reutilizável?        | Limitações                                                 |
| -------------------------------- | ------------------------------------------------------------------------- | ---------------------------------------------------------- | ---------------- | -------------------- | ---------------------------------------------------------- |
| Runner                           | pytest 9.1.1 + pytest-django                                              | `pyproject.toml`                                           | PG               | Sim                  | `-m 'not integration'` por padrão; um único marker         |
| Banco                            | PostgreSQL + pgvector obrigatórios; sem fallback SQLite                   | `config/settings/base.py`, `test.py`                       | PG 18 `[H]`      | Sim                  | `base.py` carrega `.env` e herda `DB_HOST`                 |
| Transações                       | `django_db(transaction=True)` em 47 módulos                               | —                                                          | PG               | Sim                  | Flush com worker vivo conflita; é preciso encerrá-lo antes |
| Fixture A/B                      | `tenants`: 2 instituições, admin/member, 2 assistants e 2 documentos cada | `test_documents_api.py`                                    | PG               | **Sim**              | Sem arquivo, chunks ou marcadores                          |
| Mundo adversarial                | `world`, `channel()`                                                      | `test_security_adversarial.py`                             | PG               | Parcial              | Chunks por ORM; `vector()` constante                       |
| Outras fixtures                  | `people`, `env`, `setup_widget`, `institution_env`                        | diversos                                                   | PG               | Sim                  | `setup_widget` substitui `answer_question`                 |
| Concorrência                     | `_start`, `_join`, `_assert_waiting…` via `pg_blocking_pids`              | `test_document_processing_concurrency.py`                  | PG               | **Sim**              | Threads no mesmo processo                                  |
| Celery eager                     | `memory://`, `ALWAYS_EAGER=True`                                          | `config/settings/test.py`                                  | —                | Sim                  | Não prova broker                                           |
| Redis, worker em thread          | `start_worker(pool="solo")`                                               | `test_jobs_integration.py`                                 | Redis            | Sim                  | Só `ping`                                                  |
| Redis, worker em **subprocesso** | `celery -P solo` com fila única                                           | `test_observability_x01.py`, `observability_x01_worker.py` | PG + Redis       | **Base do BK-023**   | Fake com falha fixa; polling com deadline                  |
| Cache Redis                      | Buckets entre processos                                                   | `test_security_cache_integration.py`                       | Redis            | Sim                  | `cache.clear()` executa FLUSHDB                            |
| Cache indisponível               | Porta fechada real                                                        | `test_observability_operational_proof.py` (C08)            | —                | Técnica reutilizável | É cache, não broker                                        |
| Provider                         | Fake da classe `openai.OpenAI`; guarda autouse                            | `conftest.py`, `test_generation.py`, `test_embeddings.py`  | —                | Sim                  | **A guarda não alcança subprocessos**                      |
| Eventos                          | `observed_events`, `read_events`, `reconstruct`                           | `conftest.py`, `config/observability/`                     | —                | Sim                  | —                                                          |
| JavaScript                       | `node --test`, zero npm                                                   | `js/*.test.mjs`                                            | —                | Sim                  | DOM simulado                                               |
| **Navegador**                    | Chrome headless via CDP nativo                                            | `js/{widget,feedback,panel}-browser-smoke.mjs`             | Chrome, Node, PG | **Sim**              | RAG substituído; fora do pytest e da CI                    |
| Servidor e página externa        | WSGI:8000 + hosts 8081/8082                                               | `widget_browser_server.py`                                 | PG               | **Sim**              | Portas fixas; uma instituição                              |
| Launcher de navegador            | Portas 193xx isoladas                                                     | `f06_browsers.py`, `f06_verify.py`                         | Docker           | Parcial              | Preso a `clarus-bk012-postgres:55432`                      |
| Mutações                         | Runners próprios                                                          | `run_bk021_mutations.py` e outros                          | PG               | Técnica              | Específicos por épico                                      |
| CI                               | 1 workflow, **só hashes de fonte**                                        | `.github/workflows/bk022-contracts.yml`                    | —                | Estender             | Nenhum teste comportamental                                |
| Docker Compose                   | **Inexistente**                                                           | —                                                          | —                | —                    | Contêineres manuais                                        |
| Artefatos locais `[E]`           | Docker CLI, Node e Chrome presentes                                       | —                                                          | —                | Sim                  | Estado dos contêineres não consultado                      |

**Comandos existentes:** `pytest`; `pytest -m integration`; `node --test backend/tests/js/*.test.mjs`; `python -m tests.verify_bk022_sources`.

---

# 5. Existing Coverage and Reusable Assets

**Não repetir:**
- Extração, limites e normalização: `test_document_processing`, `test_security_documents`.
- Fencing por generation e attempt: `test_each_identity_fence…`, `test_obsolete_claim`.
- Swap atômico e rollback: `test_swap_insert_failure_rolls_back_delete`, `test_two_workers_serialize_complete_swaps`.
- Filtros SQL individuais do retrieval: `test_real_search_scopes_before_limit`, `test_adversarial_tenant_isolation`.
- Matriz 4×4 de canais: `test_CD01_four_by_four_channels`.
- Tokens, rotação e revogação: `test_integrations`, `test_integration_concurrency`.
- Feedback: `test_feedback`, `test_feedback_transactions`.
- Mapeamento de erros do SDK: `test_embeddings`, `test_generation`, `test_F06_provider_categories`.
- Contratos v5: `test_cohort_*`, `test_f08_acceptance`.

**Reutilizar diretamente:** `tenants`, `channel()`, `_start/_join`, o padrão de subprocesso do X-01, `observed_events`, o cliente CDP, `widget_browser_server.py`, `live_channels` e `publish_hf`.

---

# 6. Actual Component and Integration Boundaries
*(Artefato C)*

```text
Página host (outra origem) ─ loader.js ─► iframe /widget/<uuid>/ (CSP frame-ancestors)
   postMessage {resize}                         │ fetch same-origin, "Authorization: Widget"
                                                ▼
Admin (Token) ─► POST /documents/ ─► POST /{id}/file/ ─► FileSystemStorage (antes do commit)
                                        │ atomic: lock Document + INSERT DocumentFile
                                        └ on_commit(robust) ─► jobs.publish ─► Redis
                                                                   │ 3 inteiros, JSON
              process_document: claim ► read ► extract ► normalize ► chunk_check ► finalize(READY)
                                                                   │ on_commit ─► Redis (2 inteiros)
              index_document: snapshot READY+attempt ► embed (OpenAI) ► lock ► DELETE+INSERT chunks
                                                                   ▼
Chat / Widget / Integração ─► _run_turn ─► cota (cache) ─► INSERT USER (commit)
      ─► embed pergunta ─► SQL pgvector exato (4 filtros + assistant) ─► seleção ─► OpenAI responses
      ─► INSERT ASSISTANT + sources (commit) ─► capture(gap, gate off) ─► 201
      ─► Feedback PUT ─► Analytics v5 (gates fechados)
```

O turno é **síncrono** no processo web. Celery só participa do fluxo documental. Uma falha de broker **não** afeta perguntas sobre documentos já indexados, e nenhum teste comprova isso.

| #   | Fronteira                  | Dados / IDs            | Autorização             | Falha                             | Evidência atual                         | Lacuna                                        |
| --- | -------------------------- | ---------------------- | ----------------------- | --------------------------------- | --------------------------------------- | --------------------------------------------- |
| B1  | HTTP → DocumentFile        | multipart / PK         | Token + admin + escopo  | 409, 503                          | Real (PG)                               | —                                             |
| B2  | DRF → storage              | bytes / UUID           | via B1                  | `storage_unavailable`             | FS real em `tmp_path`                   | —                                             |
| B3  | Commit → Redis             | JSON, inteiros         | —                       | Evento `task.publish_failed`, 201 | Sucesso real (X-01); **falha simulada** | Falha real                                    |
| B4  | Redis → worker             | task                   | Recarrega do banco      | Retry ou Reject                   | Real (X-01, solo)                       | Redelivery, morte de worker                   |
| B5  | Worker → extração          | TXT, PDF, DOCX         | FK do banco             | FAILED                            | Real in-process; TXT cross-process      | PDF/DOCX no subprocesso                       |
| B6  | Finalize → index           | doc, attempt           | fence                   | READY sem chunks                  | Real (X-01)                             | Sucesso consultado depois                     |
| B7  | embed → OpenAI             | textos                 | —                       | Transient ou permanente           | Fake na classe do SDK                   | Aceito                                        |
| B8  | index → pgvector           | vetor 1536             | institution do Document | rollback                          | Real                                    | Vetor gravado pelo worker e depois recuperado |
| B9  | retrieval → pgvector       | institution, assistant | Conversation            | 503                               | Real, **chunks por ORM**                | Chunks vindos do pipeline                     |
| B10 | Contexto → provider        | `input`                | B9                      | 502, 503                          | Capturado (AT02)                        | Com dados do pipeline                         |
| B11 | Turno → Message/sources    | JSON                   | dono                    | USER persiste                     | Real                                    | —                                             |
| B12 | Navegador → Widget         | token                  | hash da sessão          | 401, 404, 429                     | Chrome real, **RAG substituído**        | Resposta documental real                      |
| B13 | Host → iframe              | postMessage            | frame-ancestors         | bloqueio CSP                      | Chrome real                             | Same-site apenas (SY-05)                      |
| B14 | Backend externo → exchange | credencial             | hash                    | 401, 404                          | Real, RAG substituído ou chunk ORM      | Pipeline                                      |
| B15 | Message → Feedback         | UUID                   | dono da Conversation    | 404                               | Real                                    | Mensagem vinda do pipeline                    |
| B16 | Turno → Analytics          | contribuições          | gates                   | indisponível                      | Real (F08)                              | Nenhuma crítica                               |

---

# 7. Test-Level Classification
*(Artefato D)*

| Nível                           | Fronteiras reais                   | Simulado                    | Garante                       | Não garante                    |
| ------------------------------- | ---------------------------------- | --------------------------- | ----------------------------- | ------------------------------ |
| A — interno                     | Python, DRF                        | provider, retrieval, broker | Regras                        | Integração                     |
| A-eager                         | on_commit + task no mesmo processo | broker                      | Ordem do commit               | Redis, serialização            |
| B — PG/pgvector                 | SQL, constraints, locks, vetor     | provider, broker            | Persistência e isolamento     | Processos                      |
| C1 — worker em thread           | Redis                              | provider                    | Publicação e consumo          | Memória isolada                |
| C2 — worker em subprocesso solo | Redis + processo + PG              | provider                    | Serialização e contexto limpo | prefork, SIGKILL Linux         |
| D — API                         | Views, auth, PG (+C2)              | provider, WSGI              | Fluxo público                 | JavaScript, CSP                |
| E — navegador                   | Chrome, WSGI, PG                   | provider                    | Embedding, DOM, storage       | TLS, proxy, outros browsers    |
| F — externo real                | OpenAI, deploy                     | —                           | Compatibilidade externa       | **Fora do escopo recomendado** |

---

# 8. T01 — Full Document-to-Answer Pipeline

**Status: PARTIAL.** Cada trecho tem teste; a composição é **MISSING**.

| Trecho                          | Evidência                                                                | Nível         |
| ------------------------------- | ------------------------------------------------------------------------ | ------------- |
| Upload → dispatch               | `test_upload_dispatch_after_commit_and_eager_processing` (index mockado) | A-eager/B     |
| Upload → Redis → worker → embed | X-01 (termina em falha)                                                  | C2            |
| Processamento + index atômico   | `test_valid_document_processing_and_atomic_index`                        | B             |
| Retrieval → contexto → fontes   | AT02/AT05                                                                | D, chunks ORM |

**Menor cenário adicional (S-01):**
1. `POST /api/documents/` e `POST …/file/` pela API.
2. Worker em subprocesso consome `process_document` e `index_document`.
3. `POST …/messages/` no Chat.

**Asserções:**
- `status=ready`; `processed_text` igual ao esperado.
- Chunks com `position` contígua e `text == chunk_text(processed_text)`.
- `institution_id`, modelo e vetor iguais ao fake recalculado no processo de teste.
- `input` capturado **na fronteira do SDK** contém o marcador.
- `sources[].chunk_ids` são subconjunto das PKs gravadas pelo worker.
- Controle: a mesma pergunta **antes** da indexação retorna `insufficient_context` sem chamada de geração.

**Variações:** PDF e DOCX no mesmo worker, e documento inválido → `failed`, zero embeddings e ausente das fontes.

---

# 9. T02 — Widget End-to-End

**Status: PARTIAL.**

| Tipo                 | Estado                                                                                                          |
| -------------------- | --------------------------------------------------------------------------------------------------------------- |
| API                  | Forte: `test_widget.py` (sessão, hash, TTL, isolamento, 401/404)                                                |
| Componente JS        | Forte: `widget-{api,controller,loader,render,state}.test.mjs`                                                   |
| Navegador            | IMPL + EXEC no BK-019 F06 `[H]`: loader duplicado, sessão sob demanda, histórico, 429, expiração, despublicação |
| Navegador + RAG real | **MISSING**                                                                                                     |

O BK-021 registra o smoke manual de navegador como NOT RUN. O resumo de validação do BK-022 não registra execução. Após as mudanças desses épicos, o comportamento em navegador está **UNVERIFIED**.

**Adicional:** S-10, perguntar no Chrome e receber resposta e fonte de documento do pipeline, com reload e Feedback. Os demais estados já estão no smoke: **reexecutar, não reescrever**.

---

# 10. T03 — End-to-End Tenant Isolation

**Status: PARTIAL**, com base forte nos níveis B e D.

| Propriedade                                       | Estado                                         |
| ------------------------------------------------- | ---------------------------------------------- |
| Documentos, arquivos, ações administrativas       | COVERED (AT01, RB01, TI01)                     |
| Retrieval por filtros                             | COVERED (chunks ORM)                           |
| Contexto e fontes                                 | COVERED nos 3 canais (AT02, chunks ORM)        |
| Conversations, sessões, Feedback                  | COVERED (CD01, AT03)                           |
| Indexação pelo worker                             | PARTIAL (X-01 verifica eventos, não retrieval) |
| A e B indexados pelo pipeline e recuperados       | **NOT COVERED**                                |
| Simultaneidade A/B no mesmo worker e processo web | PARTIAL (contexto de log no X-01)              |
| Indicadores                                       | COVERED (F08, summary)                         |

**Dois riscos de falso negativo a evitar:**
1. Em `live_channels`, A e B têm o mesmo nome e o mesmo texto ("Prazo de quinze dias."). Um vazamento de contexto **não seria detectável** por esse teste. Ele não afirma isso, mas não pode ser citado como prova de T03.
2. Há três filtros de tenant redundantes em `search_chunks`. Remover só um pode não alterar o resultado. A mutação de aceite deve remover **todos juntos**. Os individuais já são cobertos por `test_real_search_scopes_before_limit`.

**Requisito central:** o chunk de B deve ter similaridade **maior ou igual** à de A para a pergunta de A. Assim, só o filtro de escopo explica a ausência.

---

# 11. T04 — External Page Integration

**Status: PARTIAL.** Mecanismo: `loader.js` → iframe com sandbox → chamadas same-origin dentro do iframe. Não há CORS.

Já provado em Chrome `[H]`: `frame-ancestors` permite e nega, storage inacessível ao host, CSS agressivo, postMessage de resize.

**O que só o navegador pode provar e ainda falta:**
- **Cross-site real.** O smoke usa `localhost:8081` → `localhost:8000`: origens distintas, mas **mesmo site**. Particionamento de storage de terceiros não é exercitado. Com o host em `http://127.0.0.1:<p>` e o Clarus em `localhost`, o cenário vira cross-site sem dependência nova, e a origem loopback já é aceita em modo dev.
- **Falha de rede real.** O smoke descarta a resposta após a entrega (`TypeError` simulado). Usar CDP `Network.emulateNetworkConditions` offline.
- **CSP do host.** `docs/widget.md` exige `script-src` e `frame-src`, mas nenhum host de teste envia CSP.

**Não necessário:** hospedagem pública, TLS, Playwright ou Cypress.

---

# 12. T05 — Authenticated Institutional Context

**Status: COVERED na autenticação; PARTIAL no sistêmico.**

`test_integrations.py` (1052 linhas), concorrência e AT05 cobrem:
- token inválido, rotação, revogação e expiração;
- injeção de campos de autoridade;
- identidade case-sensitive, outra integração e outra instituição;
- credenciais entre canais.

**Cenário mínimo (S-12):** admin cria Integration e credencial **pela API** → exchange → Conversation → pergunta sobre documento do pipeline, capturando `input` e fontes. Negativos no mesmo mundo:
- credencial B contra Conversation A → 404;
- `institution` injetado → 400;
- segunda identidade → 404;
- `metadata` nunca aparece no `input`.

Não reabrir o BK-016.

---

# 13. T06 — Broker Failure

**Status: NOT COVERED com falha real; COVERED no tratamento local simulado.**

Os testes atuais usam `patch.object(task, "delay", side_effect=RuntimeError)`. Isso prova que a exceção é absorvida. Não prova latência, o tipo de erro real (`kombu.exceptions.OperationalError`) nem o que ocorre em socket pendurado.

| Cenário                             | Comportamento esperado                                     | Como, em ambiente isolado                                     |
| ----------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------- |
| Conexão recusada                    | 201, `pending`, evento `task.publish_failed`, tempo finito | Porta local fechada                                           |
| **Broker silencioso**               | 201 em tempo limitado                                      | Listener TCP próprio que aceita e não responde. **Ver SY-01** |
| Recuperação                         | `/process/` publica e conclui                              | Trocar o broker da app de teste para o Redis descartável      |
| Falha só no segundo publish (index) | READY sem chunks → `index_documents` recupera              | Porta fechada na app do worker de teste                       |
| Worker ausente                      | Task na fila; `pending`; iniciar o worker conclui          | Publicar antes de iniciar o subprocesso                       |
| Republicação de retry sem broker    | Sem perda silenciosa indevida                              | **Ver SY-07**; proxy TCP próprio, fechável                    |
| Turno com broker fora               | 201 normal                                                 | Chat com broker fechado e chunks existentes                   |
| Publicação ambígua                  | Duplicata converge                                         | Coberto por T08: mesma mensagem duas vezes                    |

**Análise `[E]` do código instalado**
- Porta recusada: `Producer.publish` injeta `retry_policy` (`max_retries=3`, intervalos ≤ 1 s). A falha é **finita**, com múltiplas tentativas aninhadas.
- Timeout do canal: `_extract_failover_opts` define `timeout` (4 s por padrão), mas ele só é consultado **depois** de uma exceção. Não interrompe um socket bloqueado.
- `Channel.__init__` chama `client.ping()` sem `socket_timeout`.

Não é preciso parar nenhum Redis compartilhado: porta fechada, listener mudo e proxy TCP próprio cobrem tudo.

---

# 14. T07 — AI Provider Failure

**Status: COVERED em nível de unidade; PARTIAL sistemicamente.**

Em `test_G01_G06_H01_H05_all_channels`, o cenário `embedding` levanta o erro no **mock de `search_chunks`**, não em `embed_texts`. A cadeia exceção do SDK → `embed_texts` → `search_chunks` → turno → HTTP, com banco e retrieval reais, não é exercitada.

**Cenários**, com fake na classe `openai.OpenAI` (única fronteira, compartilhada por embeddings e geração):

| Estágio               | Falhas                                                                | Asserções                                                                            |
| --------------------- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Embedding da pergunta | timeout, 429, 401, 500                                                | 503 `retrieval_unavailable`, USER persiste, zero ASSISTANT, zero geração             |
| Geração               | timeout, 429, 5xx → 503; 401, resposta incompleta ou malformada → 502 | Sem ASSISTANT; nova pergunta conclui                                                 |
| Indexação no worker   | 401 permanente                                                        | READY, zero chunks, 1 tentativa, `recovery=reindex`; `index_documents` recupera      |
| Usage ausente         | geração OK                                                            | 201, `usage_status=not_returned`                                                     |
| Em todos              | —                                                                     | Marcador e segredo ausentes dos eventos; B responde normalmente durante a falha de A |

Para geração, cobrir um representante de cada classe em **um** canal. O mapeamento completo já tem teste.

---

# 15. T08 — Retry and Idempotency

| Propriedade                                               | Estado                                                               |
| --------------------------------------------------------- | -------------------------------------------------------------------- |
| 4 tentativas com Redis real, mesmo task_id, falha final   | COVERED (X-01)                                                       |
| Falha parcial de batch sem escrita parcial                | COVERED (eager)                                                      |
| Fencing, claims duplicados, swap                          | COVERED (B)                                                          |
| **Falha → sucesso** com Redis real                        | **NOT COVERED**                                                      |
| Mesma mensagem publicada 2× no Redis                      | **NOT COVERED**                                                      |
| Reprocessamento com **arquivo substituído**, fontes novas | PARTIAL (`test_reset_reprocess_reindex_removes_old_rows` in-process) |
| **Morte do worker e redelivery**                          | **NOT COVERED** (`acks_late`, visibility 3600 s por padrão)          |
| SIGKILL em prefork Linux                                  | UNVERIFIED (limite declarado do BK-022)                              |
| Idempotência do turno                                     | Fora de contrato: **não testar como requisito**                      |

**Operações que exigem idempotência:** `process_document`, `index_document`, Feedback PUT e `index_documents`.

**Cenário de morte:** o fake do worker sinaliza "dentro do embed" por arquivo e aguarda; o teste executa `kill()` e inicia um segundo worker com `visibility_timeout` reduzido **somente na app de teste**. Viabilidade em Windows/solo é UNVERIFIED: o Celery usa outro laço de eventos. Preferir Linux ou WSL.

---

# 16. T09 — Relevant Concurrency

| Operação                            | Risco                                  | Estado                                                       | Ação                                                   |
| ----------------------------------- | -------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------ |
| Claims simultâneos                  | Real                                   | COVERED (`pg_blocking_pids`)                                 | Reutilizar                                             |
| Dois indexadores                    | Real                                   | COVERED                                                      | Reutilizar                                             |
| Delete × claim                      | Real                                   | COVERED                                                      | Reutilizar                                             |
| Reset durante extração ou embedding | Real                                   | COVERED por injeção no seam                                  | Reutilizar                                             |
| **Retrieval × swap de chunks**      | Real (visibilidade parcial)            | **NOT COVERED**                                              | Novo, determinístico                                   |
| **Reset entre retrieval e geração** | Contrato                               | NOT COVERED                                                  | Novo: fixar a semântica (sem 500; snapshot preservado) |
| **A e B simultâneos**, web e worker | Estado global, ContextVar, current app | PARTIAL                                                      | Novo                                                   |
| Dois turnos na mesma Conversation   | Intercalação permitida                 | COVERED no contrato (`test_A02_A03_intra_turn_interleaving`) | Não duplicar                                           |
| Feedback concorrente                | Real                                   | COVERED                                                      | Reutilizar                                             |
| Credenciais, revogação              | Real                                   | COVERED                                                      | Reutilizar                                             |
| Cota institucional                  | Aproximada                             | COVERED                                                      | Não duplicar                                           |

**Retrieval × swap:** pausar a transação do indexador depois do DELETE e antes do COMMIT (wrapper de `bulk_create` com `Event`), consultar em outra conexão e exigir o conjunto antigo **completo**; após o commit, o novo **completo**. Sem sleeps.

---

# 17. T10 — Feedback and Analytics

**Status: quase COVERED.** `test_e2e1_real_three_channels…` já atravessa 3 canais → Messages → contribuições H/F → publicação de laboratório → API v5 → Feedback exato, com A/B e idempotência.

**Distinção preservada:**
- Feedback **exato**: `/api/feedback/` e card próprio.
- Indicadores **protegidos**: H/F/T, gates fechados.

**Lacunas mínimas:**
1. Feedback sobre Message do pipeline, pelo Widget no navegador; visível para o admin A e ausente para B (S-10 + S-14).
2. Com gates **padrão**, um turno e Feedback reais geram Feedback exato, **zero** `AnalyticsCohortRelease`/`Snapshot`, indicadores indisponíveis e nunca zero, e zero consumo contábil.

**Publicação:** reutilizar o F08 sem mudanças (perfil e autoridade de laboratório). Não criar outro teste de publicação, não habilitar gate e não usar harness v4.

---

# 18. T11 — Critical Regression Suite

| Suíte        | Conteúdo                                        | Serviços           | Estimativa                            |
| ------------ | ----------------------------------------------- | ------------------ | ------------------------------------- |
| R1 rápida    | Contratos + JS + `verify_bk022_sources`         | Nenhum             | Segundos (JS 1,2 s `[H]`)             |
| R2 PG        | Seleção existente + S-02, S-16, S-17, S-18      | PG                 | Minutos, **a medir**                  |
| R3 sistêmica | Cenários com worker + os 4 `integration` atuais | PG + Redis         | 4 atuais = 108 s `[H]`; novos a medir |
| R4 navegador | Smokes atuais + S-10 e S-11                     | PG + Chrome + Node | A medir                               |
| R5 global    | Suíte completa existente                        | PG                 | 94 min `[H]`                          |

**Seleção existente de R2** (marker `critical`, sem cópia de testes):
- `test_AT02_AT05_provider_boundary`, `test_CD01_four_by_four_channels`, `test_real_search_scopes_before_limit`;
- `test_two_workers_serialize_complete_swaps`, `test_claim_row_lock_serializes_attempt_allocation`;
- `test_identity_scoped_before_lookup_for_reads_and_writes`;
- `test_replacement_idempotency_history_and_no_generation`, `test_e2e1_…`, `test_default_gates_and_certification_are_closed`.

**Política:** commit → R1; PR → R1 + R2 + R3; pré-merge e release → + R4; encerramento → + R5. Nos novos cenários, **serviço ausente é `fail`, nunca `skip`**.

---

# 19. Priority Institution A/B Scenario
*(Artefato E)*

**Fixture mínima:** `tenants` existente, usando 1 assistant e 1 documento por instituição, mais um segundo assistant em A (isolamento intra-tenant), Widget publicado e Integration em A e B.

**Embedding determinístico:** bag-of-words com `hashlib` (não `hash()`, que varia por processo), projetado em 1536 dimensões e normalizado. A similaridade é real e recalculável em qualquer processo.

|            | A                    | B                                            |
| ---------- | -------------------- | -------------------------------------------- |
| Documento  | `Manual-A`           | `Manual-B`                                   |
| Tema comum | "prazo de matrícula" | "prazo de matrícula" repetido, com score ≥ A |
| Marcador   | `EVID-A-<uuid>`      | `EVID-B-<uuid>`                              |

**Asserções por fronteira**

| Passo                     | Positiva                                                           | Negativa                                                         |
| ------------------------- | ------------------------------------------------------------------ | ---------------------------------------------------------------- |
| Upload / storage          | 201; blob existe                                                   | A em documento de B → 404; B permanece íntegro                   |
| Worker                    | Um único worker processa A e B                                     | Cada `document.processing` com a institution do próprio Document |
| Chunks                    | Textos e vetores exatos                                            | Nenhum chunk com marcador cruzado                                |
| **Pré-condição da prova** | Consulta vetorial **sem escopo**, feita pelo teste, traz B no topo | Se não trouxer, o teste **falha**: o controle perdeu potência    |
| Retrieval                 | Wrapper passivo em `rag.search_chunks` captura PKs de A            | Nenhuma PK de B nem do assistant A2                              |
| Geração                   | `input` contém `EVID-A`                                            | Não contém `EVID-B`, nome de B ou prompt de B                    |
| Fontes                    | `Manual-A`                                                         | Nada de B                                                        |
| Controle recíproco        | B pergunta e recebe `EVID-B`                                       | B não vê `EVID-A`                                                |
| Conversation / sessão     | Dono lê                                                            | Cruzados → 401 ou 404; nenhuma Message criada                    |
| Feedback / indicadores    | Contado em A                                                       | Contagem de B inalterada                                         |

**Mutações obrigatórias:**
1. Remover juntos todos os filtros de tenant e assistant.
2. Remover só o filtro de assistant (caso A2).
3. Trocar a institution gravada nos chunks.
4. Fontes calculadas de `chunks` em vez de `selected`.

Cada uma precisa falhar por asserção específica, não por erro de fixture.

**Divisão em 4 testes, para diagnóstico localizado:** S-01 pipeline, S-03 isolamento A/B, S-10 Widget em navegador, S-14 Feedback/Analytics.

---

# 20. Mocks, Fakes and False-Positive Risks
*(Artefato F)*

| Teste                                                     | Componentes reais                         | Simulados                                                         | Comprova                              | Não comprova                     |
| --------------------------------------------------------- | ----------------------------------------- | ----------------------------------------------------------------- | ------------------------------------- | -------------------------------- |
| X-01                                                      | HTTP client, Redis, subprocesso, PG       | SDK OpenAI                                                        | Correlação, 4 tentativas, falha final | Retrieval, sucesso de A          |
| `test_jobs_integration`                                   | Redis, worker em thread                   | —                                                                 | ping e falha                          | Tasks de domínio                 |
| AT02/AT05, CD01                                           | Auth, SQL, pgvector, RAG, `generate_text` | `embed_texts`, SDK, chunks ORM                                    | Contexto e fontes                     | Indexação                        |
| `test_real_search_scopes…`                                | SQL                                       | embed, geração                                                    | Filtros antes do LIMIT                | Pipeline                         |
| F08 e2e1                                                  | 3 canais, pgvector, Analytics             | embed, `generate_text`, chunks ORM, relógio                       | Contribuições e API                   | Contexto A/B (textos idênticos)  |
| `test_G01_G06…`                                           | Turno e eventos, 3 canais                 | **`search_chunks`**, SDK                                          | Classificação                         | Falha real de embedding no turno |
| `test_upload_dispatch…eager`                              | Upload, extração                          | Broker, index                                                     | Ordem commit/dispatch                 | Redis                            |
| `test_broker_failure…`, `test_index_publication_failure…` | Upload ou finalize, PG                    | **`.delay`**                                                      | Absorção da exceção                   | Broker real, latência            |
| `test_transient_second_batch…`                            | PG, task                                  | SDK, eager                                                        | Sem escrita parcial                   | Redis                            |
| Locks (processing, indexing)                              | PG, threads                               | embed                                                             | Serialização                          | Processos                        |
| `test_conversation_sources`                               | index, PG                                 | embed, `answer_question`                                          | Snapshot                              | Retrieval                        |
| `test_widget`, `test_integrations`                        | API, PG                                   | **`answer_question`**                                             | Sessão e auth                         | RAG                              |
| C08                                                       | Porta fechada real (cache)                | —                                                                 | Cache fora → 500                      | Broker                           |
| Smokes de navegador                                       | Chrome, WSGI, PG                          | **`answer_question`**; no painel, também `process_document.delay` | UI, CSP, sessão                       | RAG; worker                      |

**Regra para os novos testes:** o único substituto permitido é a classe `openai.OpenAI`. Wrappers **passivos** de captura são aceitos.

**Guarda em subprocesso:** a proteção autouse não alcança workers. O bootstrap novo deve:
- substituir a classe **antes** de `django.setup()`;
- impor chave sintética;
- bloquear qualquer conexão de saída fora de loopback.

---

# 21. PostgreSQL, Redis, Celery and Browser Strategy

| Tema        | Estratégia                                                                                  |
| ----------- | ------------------------------------------------------------------------------------------- |
| PG/pgvector | Contêiner descartável `pgvector/pgvector:pg18`, porta loopback própria, nome e label BK-023 |
| Redis       | Contêiner descartável `redis:7.4.11` separado; DB0 broker, DB1 cache                        |
| Worker      | Subprocesso `-P solo` (padrão X-01), fila única por teste; prefork só em Linux              |
| Espera      | Condição observável (estado no banco ou evento terminal), deadline e `worker.poll()`        |
| HTTP        | Test client para API; WSGI real só no navegador                                             |
| Provider    | Fake único, importável pelos dois processos, com roteiro por arquivo ou variável            |
| Navegador   | CDP existente; parametrizar `widget_browser_server.py` para RAG real opt-in                 |
| Portas      | Dinâmicas, ou as 193xx do launcher atual                                                    |

---

# 22. Environment Isolation and Cleanup

| Risco                       | Proteção atual                         | Lacuna → medida                                                                           |
| --------------------------- | -------------------------------------- | ----------------------------------------------------------------------------------------- |
| Banco errado                | Prefixo `test_` do Django              | `DB_HOST` pode vir do `.env` → exigir `DB_*` explícitos e marcador de cluster descartável |
| Broker errado               | Variável dedicada, fila única          | Sem prova de descartabilidade → exigir loopback + chave-sentinela                         |
| FLUSHDB por `cache.clear()` | Documentação                           | Recusar DB igual ao do broker                                                             |
| Mensagens órfãs             | Delete de queue e exchange             | Retry com ETA e `unacked` → verificar o resíduo no teardown                               |
| Worker órfão                | `terminate` em `finally`               | Escalar para `kill` após timeout; registrar PID                                           |
| Flush × worker vivo         | Encerramento dentro do teste           | Manter como invariante da fixture                                                         |
| Arquivos                    | `MEDIA_ROOT=tmp_path` autouse          | Passar ao subprocesso (X-01 já faz)                                                       |
| OpenAI                      | Guarda autouse                         | Estender aos subprocessos                                                                 |
| Browser                     | Perfil temporário; recusa DB existente | `try/finally` já presente                                                                 |
| `-n` paralelo               | Não usado                              | R3 e R4 seriais                                                                           |
| Estado residual             | —                                      | Executar R3 **duas vezes seguidas** e em ordem invertida                                  |

`TESTING` ou `settings.test` não bastam como prova de isolamento. O preflight deve **falhar fechado**.

---

# 23. Existing Test Coverage Matrix
*(Artefato A)*

| Task | Testes existentes              | Fronteiras reais | Cobertura efetiva                       | Lacunas                              | Adicionais           | Ambiente                |
| ---- | ------------------------------ | ---------------- | --------------------------------------- | ------------------------------------ | -------------------- | ----------------------- |
| T01  | X-01, `test_indexing`, AT02    | B1–B11 em partes | PARTIALLY                               | Composição                           | S-01, S-02           | PG+Redis                |
| T02  | `test_widget`, JS, smoke       | B12              | PARTIALLY; navegador UNVERIFIED no HEAD | RAG real                             | S-10                 | PG+Redis+Chrome         |
| T03  | AT/CD/TI, X-01, F08            | B1, B9–B11, B15  | PARTIALLY                               | A/B pelo pipeline                    | S-03, S-04, mutações | PG+Redis                |
| T04  | Smoke                          | B13              | PARTIALLY                               | Cross-site, CSP host, offline        | S-11                 | Chrome                  |
| T05  | `test_integrations*`           | B14              | COVERED (auth) / PARTIALLY              | Pipeline                             | S-12                 | PG+Redis                |
| T06  | `.delay` simulado              | —                | NOT COVERED                             | Falha real                           | S-20 a S-25          | TCP local, Redis        |
| T07  | embeddings, generation, obs_ai | B7, B10          | PARTIALLY                               | Cadeia completa                      | S-30 a S-32          | PG, Redis               |
| T08  | X-01, fencing                  | B4–B8            | PARTIALLY                               | Sucesso após retry, duplicata, morte | S-40 a S-44          | PG+Redis; ENV-DEPENDENT |
| T09  | Locks                          | PG               | PARTIALLY                               | Retrieval × swap, A/B simultâneo     | S-16, S-17, S-04     | PG, Redis               |
| T10  | feedback, F08                  | B15, B16         | COVERED / PARTIALLY                     | Vínculo com pipeline, gates off      | S-14                 | PG+Redis                |
| T11  | Nenhuma seleção nomeada        | —                | NOT COVERED                             | Seleção, preflight                   | Marker + runner      | Todos                   |

---

# 24. Proposed Systemic Acceptance Matrix
*(Artefato G)*

P positivo, N negativo, A adversarial, R recuperação. O único substituto é o SDK, salvo indicação.

| ID   | Task    | Tipo  | Cenário                                                 | Fronteiras reais       | Asserções-chave                                                | Ambiente   | Lacuna             |
| ---- | ------- | ----- | ------------------------------------------------------- | ---------------------- | -------------------------------------------------------------- | ---------- | ------------------ |
| S-01 | T01     | P     | Upload TXT → resposta (Chat)                            | B1–B11                 | §8                                                             | C2+D       | Composição         |
| S-02 | T01/T09 | P     | Upload → resposta **in-process**, versão rápida         | B1, B2, B5–B11 (eager) | Idem, sem alegar broker                                        | B          | Regressão rápida   |
| S-03 | T03     | P/N/A | A/B completo nos 3 canais                               | B1–B15                 | §19                                                            | C2+D       | A/B pipeline       |
| S-04 | T03/T09 | A     | Uploads e turnos A/B simultâneos com barreira           | B3–B11                 | Nenhum cruzamento; contexto limpo                              | C2         | Concorrência       |
| S-05 | T01     | N     | PDF corrompido                                          | B1–B5                  | `failed`, 0 embeddings, fora das fontes; B intacto             | C2         | Subprocesso        |
| S-06 | T01     | P     | PDF e DOCX válidos                                      | B5–B10                 | Marcador no `input`                                            | C2         | Subprocesso        |
| S-07 | T01/T08 | R     | `/process/` → DELETE → novo arquivo                     | B1–B11                 | Evidência nova; antiga ausente; fonte histórica preservada     | C2         | Pipeline           |
| S-08 | T03     | N     | Move documento A1→A2 após indexar                       | B8–B10                 | Só A2 recupera                                                 | C2         | Dados do pipeline  |
| S-10 | T02/T10 | P     | Chrome: pergunta, fonte, reload, Feedback               | B12, B15 + pipeline    | DOM + `input` capturado + banco                                | E          | RAG real           |
| S-11 | T04     | P/N   | Host cross-site com CSP; origem negada; offline         | B13                    | Iframe funciona; violação CSP; sem replay                      | E          | SY-05              |
| S-12 | T05     | P/N   | Integração completa                                     | B14 + pipeline         | §12                                                            | C2+D       | Pipeline           |
| S-13 | T02/T03 | A     | Token Widget A no Widget B, com dados reais nos dois    | B12                    | 404; Message e chamadas inalteradas                            | D          | Dados reais        |
| S-14 | T10     | P/N   | Gates padrão                                            | B15, B16               | §17                                                            | D          | Gates off          |
| S-15 | T10     | N     | Feedback em USER, inexistente, outra sessão, B          | B15                    | 404; contagens iguais                                          | D          | Dados reais        |
| S-16 | T09     | A     | Retrieval × swap                                        | PG                     | Conjunto completo antigo **ou** novo                           | B          | Não coberto        |
| S-17 | T09     | A     | Reset entre retrieval e geração                         | PG                     | Semântica aprovada                                             | B          | Não coberto        |
| S-18 | T09     | A     | Dois `process_document` + index até o fim               | PG                     | 1 READY, conjunto único                                        | B          | Cadeia             |
| S-20 | T06     | N     | Broker recusado no upload                               | B3                     | 201, `pending`, evento, tempo finito                           | TCP        | Real               |
| S-21 | T06     | N     | **Broker silencioso**                                   | B3                     | Tempo limitado (valor da D-08)                                 | TCP        | SY-01              |
| S-22 | T06     | R     | Recuperação por `/process/`                             | B3–B8                  | Generation+1, READY, chunks                                    | C2         | Real               |
| S-23 | T06     | R     | Worker ausente → inicia                                 | B4                     | Conclui sem republicar                                         | C2         | Real               |
| S-24 | T06     | N/R   | Publish do index falha                                  | B6                     | READY sem chunks → `index_documents`                           | C2         | Real               |
| S-25 | T06     | P     | Turno com broker fora                                   | B9–B11                 | 201                                                            | D          | Independência      |
| S-30 | T07     | N/R   | Embedding da pergunta falha (4 classes)                 | B7, B9                 | §14                                                            | D          | Seam errado em G01 |
| S-31 | T07     | N/R   | Geração falha (503 e 502)                               | B10                    | §14                                                            | D          | Cadeia             |
| S-32 | T07     | N/R   | 401 na indexação                                        | B7, B8                 | 1 tentativa; READY; reindex                                    | C2         | Real               |
| S-33 | T07     | P     | Usage ausente                                           | B10                    | 201, `not_returned`                                            | D          | Cadeia             |
| S-40 | T08     | R     | Embedding falha 1×, sucesso na 2ª                       | B4–B8                  | attempts [1,2], mesmo task_id, conjunto único, **resposta OK** | C2         | Real               |
| S-41 | T08     | A     | Mesma mensagem 2× (process e index)                     | B4–B8                  | Conjunto único e contíguo; estado READY                        | C2         | Real               |
| S-42 | T08     | R     | Storage falha 4×                                        | B2, B4                 | `failed/storage_unavailable`                                   | C2         | Real               |
| S-43 | T08     | A/R   | Morte do worker e redelivery                            | B4                     | Conclui; sem parcial                                           | C2 Linux   | ENV-DEPENDENT      |
| S-44 | T06/T08 | A     | Republicação de retry sem broker                        | B4                     | Estado recuperável; evento coerente                            | C2 + proxy | SY-07              |
| S-50 | T11     | —     | Mutações §19 + swap + retry                             | —                      | 100% detectadas por asserção                                   | C2         | —                  |
| S-51 | T11     | —     | Preflight fecha sem serviço ou com alvo não descartável | —                      | Falha explícita                                                | —          | SY-09/10           |
| S-52 | T11     | —     | Repetição e ordem invertida                             | —                      | Mesmo resultado, zero resíduo                                  | C2         | AC-17              |

**Grupo J da missão:** R1, R2 e a seleção existente, sem testes novos.

---

# 25. Findings and Gaps by Severity
*(Artefato H)*

Nenhum CRITICAL ou HIGH **comprovado**. Nenhum vazamento entre instituições foi identificado.

| ID        | Sev.                           | Tipo                             | Task / fronteira | Evidência e causa                                                                                                       | Esperado × demonstrado                    | Risco                                                        | Proposta                                                        | Teste           | Decisão | Bloqueia impl. / encerramento  |
| --------- | ------------------------------ | -------------------------------- | ---------------- | ----------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- | ------------------------------------------------------------ | --------------------------------------------------------------- | --------------- | ------- | ------------------------------ |
| **SY-01** | MEDIUM; **HIGH se confirmado** | Possível defeito funcional `[I]` | T06 / B3         | `kombu/transport/redis.py:646-647` sem timeouts; nenhuma `CELERY_BROKER_TRANSPORT_OPTIONS`                              | 201 best-effort × latência nunca medida   | Esgotar processos web; travar worker solo no `finalize`      | Experimento S-21 primeiro                                       | S-21            | D-08    | Não / **Sim**                  |
| SY-02     | MEDIUM                         | Lacuna sistêmica                 | T01              | Cadeia cortada em todos os testes                                                                                       | Fluxo × partes                            | Regressão na junção                                          | Pacote 1                                                        | S-01            | —       | Não / Sim                      |
| SY-03     | MEDIUM                         | Lacuna                           | T03              | Chunks ORM; `live_channels` com textos iguais                                                                           | Isolamento do dado indexado × só SQL      | Vazamento não detectado                                      | Pacote 1                                                        | S-03 + mutações | D-07    | Não / Sim                      |
| SY-04     | MEDIUM                         | Lacuna                           | T02              | `widget_browser_server.py` substitui `answer_question`                                                                  | Widget com RAG × UI isolada               | Quebra de contrato API/UI                                    | Modo RAG real                                                   | S-10            | D-05    | Não / Sim                      |
| SY-05     | MEDIUM                         | Falso positivo potencial         | T04 / B13        | `localhost:8081` ↔ `localhost:8000`, mesmo site                                                                         | Cross-site × cross-origin same-site       | Storage particionado não exercitado                          | Host em `127.0.0.1`                                             | S-11            | D-06    | Não / Sim                      |
| SY-06     | MEDIUM                         | Lacuna                           | T06              | `.delay` com `RuntimeError`                                                                                             | Falha real × absorção                     | Mascara SY-01                                                | S-20, S-22 a S-25                                               | idem            | D-03    | Não / Sim                      |
| SY-07     | MEDIUM                         | Comportamento UNVERIFIED `[I]`   | T08 / B4         | `celery/app/task.py:786-788`: falha ao republicar → `Reject(requeue=False)`; antes, o domínio já emitiu `outcome=retry` | Retry ou falha visível × não exercitado   | `PROCESSING` parado ou READY sem chunks, com evento enganoso | Experimento                                                     | S-44            | D-08    | Não / decisão                  |
| SY-08     | MEDIUM                         | Limitação ambiental              | T08 / B4         | Sem prova de redelivery nem prefork                                                                                     | At-least-once × não provado               | Documento parado até a visibility                            | Linux/WSL                                                       | S-43            | D-03    | Não / conforme D-14            |
| SY-09     | MEDIUM                         | Falso positivo                   | T11              | Os 4 `integration` ficam fora por padrão e **skipam** sem variável                                                      | Execução exigida × omissão silenciosa     | Verde sem Redis                                              | Fail-closed no runner                                           | S-51            | D-13    | Não / Sim                      |
| SY-10     | LOW                            | Infra                            | T11              | `cache.clear()` faz FLUSHDB; broker sem prova de descartabilidade; `.env` herdado                                       | Isolamento × convenção                    | Limpar Redis alheio                                          | Preflight                                                       | S-51            | D-12    | **Antes de executar R3** / Sim |
| SY-11     | LOW                            | Infra                            | T07              | Guarda OpenAI não cobre subprocessos                                                                                    | Proteção × por worker                     | Chamada paga                                                 | Bootstrap fail-closed                                           | Pacote 1        | —       | **Sim** / Sim                  |
| SY-12     | LOW                            | Ambiental                        | T11              | C01, `f06_verify`, `f07_verify` presos a `clarus-bk012-postgres`                                                        | Verde × vermelho ambiental                | Normalizar falha                                             | Contêiner nomeado na R5 ou exceção formal; R4 sem esse launcher | —               | D-12    | Não / política                 |
| SY-13     | LOW                            | Lacuna                           | T07              | G01 injeta erro em `search_chunks`                                                                                      | Cadeia × seam alto                        | Regressão do mapeamento                                      | S-30                                                            | S-30            | —       | Não / Sim                      |
| SY-14     | LOW                            | Lacuna                           | T09              | Retrieval × swap sem teste                                                                                              | Atomicidade visível × escrita serializada | Leitura parcial futura                                       | S-16                                                            | S-16            | D-09    | Não / Sim                      |
| SY-15     | LOW                            | Risco de regressão               | T02              | Último EXEC de navegador registrado: BK-019 F06                                                                         | Válido no HEAD × antigo                   | Quebra BK-021/022 invisível                                  | Reexecutar smokes **antes** de alterar                          | R4              | —       | Não / Sim                      |
| SY-16     | INFO                           | Limitação                        | T11              | CI só verifica hashes; runs UNVERIFIED                                                                                  | —                                         | —                                                            | D-11                                                            | —               | D-11    | Não / conforme D-11            |
| SY-17     | INFO                           | Restrição                        | Todas            | 123 fontes fixadas por hash; `backend/tests/` e `settings/production.py` **não** estão no contrato                      | —                                         | Mudança de produção exige novo contrato                      | Só testes                                                       | —               | D-08    | Não / Não                      |
| SY-18     | INFO                           | Contrato aceito                  | T08/T09          | Turno sem idempotência; READY sem chunks                                                                                | —                                         | —                                                            | Não testar como defeito                                         | —               | —       | Não / Não                      |

---

# 26. Technical Decisions Requiring Approval
*(Artefato I)*

Consolidadas: D-02, D-04 e D-07 são resolvidas por convenções existentes e só pedem confirmação.

| ID                      | Problema e evidência | Alternativas                                                                                                       | Recomendação                                                                         | Vantagem / desvantagem                                   | Custo · risco                        | Depende de | Bloqueia impl.?     | Adiável?                   | Formal?   |
| ----------------------- | -------------------- | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------ | -------------------------------------------------------- | ------------------------------------ | ---------- | ------------------- | -------------------------- | --------- |
| **D-01** Níveis         | §7                   | Só B; B+C2+D+E; tudo em E                                                                                          | **B+C2+D+E; sem F**                                                                  | Prova cada fronteira / mais ambientes                    | Médio · baixo                        | —          | **Sim**             | Não                        | Sim       |
| D-02 PG                 | Padrão BK-022        | Compartilhado; descartável                                                                                         | Descartável                                                                          | Isolado / setup                                          | Baixo                                | D-12       | Não                 | —                          | Confirmar |
| **D-03** Celery         | X-01 existe          | Eager; solo; solo + prefork Linux                                                                                  | **Solo obrigatório; prefork em Linux só para S-43**                                  | Realista / WSL                                           | Médio · flakiness                    | D-14       | Não                 | Prefork sim                | Sim       |
| D-04 Provider           | Fakes existentes     | Fake; gravado; real                                                                                                | Fake na classe do SDK                                                                | Custo zero / sem qualidade do modelo                     | Baixo                                | —          | Não                 | —                          | Confirmar |
| **D-05** Navegador      | CDP existente        | CDP; Playwright; Selenium                                                                                          | **CDP existente**                                                                    | Zero dependência / só Chrome                             | Baixo                                | —          | Só Pacote 3         | Sim                        | Sim       |
| **D-06** Página externa | SY-05                | Same-site; `127.0.0.1` cross-site; TLS público                                                                     | **Cross-site loopback, com CSP no host**                                             | Fiel sem infraestrutura / sem TLS                        | Baixo                                | D-05       | Só Pacote 3         | Sim                        | Sim       |
| D-07 A/B                | §19                  | Nova fixture; estender `tenants`                                                                                   | Estender `tenants`                                                                   | Reuso                                                    | Baixo                                | —          | Não                 | —                          | Confirmar |
| **D-08** Broker         | SY-01, SY-07         | (a) aceitar e documentar; (b) timeouts em `production.py`; (c) em `base.py` com novo contrato de fonte; (d) outbox | **Executar S-21 e S-44 antes; se confirmado, (b) com tempo aprovado pelo produto**   | (b) fora do contrato de 123 fontes / dev e test divergem | Baixo · validar efeito no consumidor | S-21       | Não                 | **Não até o encerramento** | **Sim**   |
| **D-09** Concorrência   | §16                  | Tudo; só risco real                                                                                                | S-04, S-16, S-17, S-18. S-17: preservar o snapshot capturado, sem 500                | Focado                                                   | Baixo                                | —          | S-17                | Sim                        | Sim       |
| **D-10** Analytics      | §17                  | Novo teste de publicação; reusar F08                                                                               | **Reusar F08 + gates padrão**                                                        | Zero divulgação                                          | Baixo                                | —          | Não                 | Sim                        | Sim       |
| **D-11** CI             | SY-16                | Local; R1 na CI; R1–R3 no Ubuntu                                                                                   | **R1–R3 na CI com service containers; R4 local no início**                           | Reprodutível, dá prefork / minutos de CI                 | Médio · 1º CI comportamental         | D-12       | Não                 | Sim, até o Pacote 4        | Sim       |
| **D-12** Ambiente       | SY-10, SY-12         | Scripts ad hoc; Compose; runner Python pequeno                                                                     | **Runner + comandos `docker run` documentados**                                      | Mínimo / manual                                          | Baixo                                | —          | **Sim** (preflight) | Não                        | Sim       |
| **D-13** Evidência      | SY-09                | Logs; JUnit + JSON                                                                                                 | **JUnit XML + resumo com SHA, serviços e skips = 0**                                 | Auditável                                                | Baixo                                | —          | Não                 | Pacote 4                   | Sim       |
| **D-14** Conclusão      | §31                  | Todos; núcleo obrigatório                                                                                          | **Todos, exceto S-43/prefork, que pode fechar como limitação se Linux for inviável** | Finito                                                   | —                                    | D-03       | Não                 | Não                        | **Sim**   |
| **D-15** Base Git       | `main` local antiga  | `main`; `origin/main`; branch BK-022                                                                               | **Branch a partir de `5a0cee0`**                                                     | Base limpa                                               | Nulo                                 | —          | **Sim**             | Não                        | Sim       |

---

# 27. Infrastructure Alternatives

| Critério          | A Reusar           | B Isolada dedicada | C E2E composto | **D Híbrida**     |
| ----------------- | ------------------ | ------------------ | -------------- | ----------------- |
| T01–T11           | Não cobre T01, T06 | Sim, menos T02/T04 | Sim            | **Sim**           |
| Serviços reais    | Parcial            | PG+Redis           | Todos          | **Por fronteira** |
| Navegador         | Com mock           | Não                | Tudo nele      | **Só B12/B13**    |
| Velocidade        | Alta               | Média              | Baixa          | **Média**         |
| Reprodutibilidade | Média              | Alta               | Média          | **Alta**          |
| CI                | Trivial            | Boa                | Difícil        | **R1–R3**         |
| Custo             | Mínimo             | Médio              | Alto           | **Baixo-médio**   |
| Manutenção        | Baixa              | Média              | Alta           | **Baixa-média**   |
| Isolamento        | Parcial            | Alto               | Alto           | **Alto**          |
| Diagnóstico       | Bom                | Bom                | Ruim           | **Bom**           |

**Escolha: D.** Compose não é necessário: são dois contêineres independentes, com padrão já documentado no BK-022.

---

# 28. Recommended Minimal Test Architecture
*(Artefato J)*

```text
systemic_provider.py  fake determinístico da classe OpenAI (embedding + geração + roteiro)
systemic_worker.py    bootstrap: fake ► bloqueio de rede ► django.setup ► app Celery
systemic_support.py   preflight, filas, subprocesso, espera por condição, proxy TCP, mundo A/B
test_systemic_*.py    cenários S-xx
run_systemic.py       R1..R5, JUnit, resumo, política de skip
```

- Nenhuma dependência nova, migration ou alteração de produção.
- Nomes de arquivo **sem** `migration`, porque o `conftest.py` altera o comportamento por nome.
- Estrutura plana, como o restante de `backend/tests/`.

---

# 29. Proposed Implementation Phases
*(Artefato K)*

**Ajuste à sequência candidata: A → C → B → D.** Resiliência usa a mesma fixture de worker do Pacote 1, e SY-01 pode exigir decisão de produção cedo. O navegador tem custo independente. T03 e T05 por API entram já no Pacote 1.

|                      | P1 Fundação, pipeline, A/B               | P2 Resiliência e concorrência            | P3 Widget e página externa              | P4 Analytics e regressão                |
| -------------------- | ---------------------------------------- | ---------------------------------------- | --------------------------------------- | --------------------------------------- |
| Objetivo             | Cadeia real + isolamento                 | Falhas reais                             | Navegador com RAG real                  | Efeitos + seleção                       |
| Tasks                | T01, T03, T05                            | T06–T09                                  | T02, T04                                | T10, T11, consolidação T03              |
| Fronteiras           | B1–B11, B14                              | B3–B10                                   | B12, B13, B15                           | B15, B16                                |
| Cenários             | S-01–08, S-12, S-13, S-50 (tenant), S-51 | S-16–18, S-20–25, S-30–33, S-40–44       | S-10, S-11 + smokes atuais              | S-14, S-15, S-50, S-52                  |
| Reuso                | `tenants`, `channel`, X-01               | `_start/_join`, proxy TCP                | CDP, servidor                           | F08, `test_feedback`                    |
| Fixtures             | Mundo A/B + worker                       | + proxy TCP, listener mudo               | Modo RAG real no servidor               | Nenhuma                                 |
| Infra                | PG+Redis                                 | + Linux/WSL (S-43)                       | + Chrome                                | + CI                                    |
| Substitutos          | SDK                                      | SDK                                      | SDK                                     | SDK; laboratório F08                    |
| Riscos               | Lentidão                                 | Flakiness, SY-01                         | Portas, versão do Chrome                | Custo de CI                             |
| Decisões             | D-01, D-12, D-15                         | D-03, D-08, D-09                         | D-05, D-06                              | D-10, D-11, D-13, D-14                  |
| Aceite               | Mutações §19 detectadas; preflight fecha | Nenhum S-2x/S-4x sem condição observável | Smokes atuais passam **antes** e depois | R1–R4 com skips = 0, repetição idêntica |
| Revisão independente | Sim                                      | Sim; **checkpoint após S-21**            | Sim                                     | Sim, final                              |

---

# 30. Files and Technical Impact

| Arquivo                                                              | Ação                                      | Pacote      |
| -------------------------------------------------------------------- | ----------------------------------------- | ----------- |
| `backend/tests/systemic_{provider,worker,support}.py`                | Criar                                     | P1          |
| `backend/tests/test_systemic_{pipeline,isolation,integration}.py`    | Criar                                     | P1          |
| `backend/tests/test_systemic_{broker,provider,retry,concurrency}.py` | Criar                                     | P2          |
| `backend/tests/widget_browser_server.py`                             | Modificar: modo opt-in, padrão inalterado | P3          |
| `backend/tests/js/systemic-browser.mjs`                              | Criar                                     | P3          |
| `backend/tests/test_systemic_feedback_analytics.py`                  | Criar                                     | P4          |
| `backend/tests/run_systemic.py`                                      | Criar (preflight em P1)                   | P1/P4       |
| `pyproject.toml`                                                     | Marker `critical`                         | P4          |
| `.github/workflows/`                                                 | Novo workflow, sem alterar o atual        | P4, se D-11 |
| `docs/bk-023-*`                                                      | Relatório e evidências                    | Todos       |
| `backend/config/settings/production.py`                              | **Somente se D-08(b)**                    | P2          |
| Demais arquivos de produção                                          | **Nenhum**                                | —           |

**Alteração de produção (apenas SY-01)**
- **Por quê:** não é testabilidade. S-21 é executável hoje; a mudança só corrigiria um defeito confirmado.
- **Mudança mínima:** `CELERY_BROKER_TRANSPORT_OPTIONS` com `socket_connect_timeout` e `socket_timeout`.
- **Risco:** `socket_timeout` também afeta o consumidor. Validar contra o polling do worker.
- **Compatibilidade:** `production.py` está fora do manifesto BK-022; `base.py` e `celery.py` estão dentro.

---

# 31. Objective Acceptance Criteria
*(Artefato L; propostos, não aprovados)*

| AC                      | Verificação finita                                                        |
| ----------------------- | ------------------------------------------------------------------------- |
| AC-01 Pipeline          | S-01, S-05, S-06, S-07                                                    |
| AC-02 Banco real        | R2/R3 em PG+pgvector; versão registrada                                   |
| AC-03 Assíncrono        | S-01, S-40, S-41 com worker de PID distinto                               |
| AC-04 Widget            | S-10, S-13 + JS + `test_widget`                                           |
| AC-05 Navegador         | S-11 cross-site + smokes atuais                                           |
| AC-06 Isolamento        | S-03, S-04, S-08 + 4 mutações detectadas                                  |
| AC-07 Integração        | S-12 + `test_integrations*`                                               |
| AC-08 Broker            | S-20 a S-25; D-08 decidida                                                |
| AC-09 Provider          | S-30 a S-33                                                               |
| AC-10 Retry             | S-40, S-42, S-44 + X-01                                                   |
| AC-11 Idempotência      | S-07, S-41                                                                |
| AC-12 Concorrência      | S-04, S-16 a S-18 + locks existentes                                      |
| AC-13 Feedback          | S-10, S-15                                                                |
| AC-14 Analytics         | S-14 + F08; zero release com gates padrão                                 |
| AC-15 Segurança         | `test_security_*` verdes; `frame-ancestors` nega em S-11                  |
| AC-16 Observabilidade   | Em S-2x, S-3x e S-4x, um terminal com código e recovery; marcador ausente |
| AC-17 Reprodutibilidade | S-52: 2 execuções + ordem invertida, zero resíduo                         |
| AC-18 Falsos positivos  | Único substituto é o SDK (lint por busca nos novos arquivos) + S-50       |
| AC-19 Ambiente          | S-51; skips = 0 em R3 e R4                                                |
| AC-20 Regressão         | `run_systemic` seleciona R1–R4                                            |
| AC-21 Evidência         | JUnit + JSON com SHA, serviços, durações                                  |
| AC-22 Escopo            | Zero duplicação de §5; diff de produção vazio, salvo D-08                 |
| AC-23 Encerramento      | Revisão independente no SHA final; R5 sem **nova** falha                  |

Cada cenário deve registrar os 15 campos da §22 da missão. A matriz §24 fornece ID, task, fronteiras, substitutos, asserções e ambiente; os demais entram na docstring e no resumo JSON.

---

# 32. Dependencies, Risks and Residual Limitations
*(Artefato M)*

| Categoria                 | Item                                                                               |
| ------------------------- | ---------------------------------------------------------------------------------- |
| **Ambiental**             | Windows/solo como perfil local; contêiner F07 fixo; Chrome instalado; `gh` ausente |
| **Técnico em aberto**     | SY-01, SY-07: hipóteses por leitura, pendentes de execução                         |
| **Residual por contrato** | Sem outbox; READY sem chunks; turno não idempotente; cota aproximada               |
| **Residual pós-BK-023**   | Pergunta 50                                                                        |
| **Risco da suíte**        | Duração de R3 (backoff real com jitter); timeouts devem cobrir 1+2+4 s por cadeia  |

**Produto × ambiente:** o preflight falha com código próprio (`ENV`) antes da coleta. Depois dele, toda falha é tratada como produto ou teste até prova em contrário. Worker morto de forma inesperada, timeout sem evento e assert de domínio recebem rótulos distintos, com log do worker anexado.

---

# 33. Final Recommendation

1. **HEAD?** `2faf52f7c5e191f698fbf53442287574b2cb9055`.
2. **Branch?** `feat/bk-022-observability`; árvore idêntica a `origin/main` (`5a0cee0`).
3. **Working tree?** Limpa.
4. **Infraestrutura existente?** §4.
5. **PostgreSQL real?** Todos os testes com banco; não existe SQLite.
6. **pgvector?** `test_indexing*`, `test_rag` (busca real), `test_security_adversarial`, F08, X-01 (escrita) e avaliação.
7. **Eager?** Padrão de toda a suíte, exceto `integration`.
8. **Redis e workers reais?** `test_jobs_integration` (thread), `test_A06_B06…` e X-01 (subprocesso). O cache Redis é o quarto `integration`, sem worker.
9. **Automação de navegador?** Sim: Chrome/CDP, fora do pytest.
10. **CI?** Só contrato de fontes; execução remota UNVERIFIED.
11. **Cobertura sistêmica?** Correlação/retry (X-01), isolamento SQL → provider (AT/CD), Analytics (F08), UI do Widget (smoke).
12. **Só testes internos?** Falha de broker, falha de provider no turno completo, retry com sucesso posterior, duplicatas.
13. **Lacunas que justificam testes?** SY-01 a SY-09, SY-13 e SY-14.
14. **Pipeline integral em ambiente isolado?** Sim, com PG, Redis, subprocesso e fake do SDK `[I]`.
15. **Podem ser fakes?** Apenas a classe `openai.OpenAI`.
16. **Devem ser reais?** Views, auth, storage FS, PG, pgvector, Redis, worker, RAG e seleção; Chrome em T02/T04.
17. **Menor fixture A/B?** `tenants` + arquivo, marcador, Widget e Integration por instituição (§19).
18. **Como provar que B não interfere?** B com score ≥ A, pré-condição de potência, controle recíproco e mutação conjunta.
19. **Contexto enviado?** Capturar `input` em `responses.create`.
20. **Indexação e retrieval?** Comparar chunks e vetores com o fake recalculado; PKs recuperadas = PKs gravadas pelo worker.
21. **O que exige navegador?** Embedding, CSP, storage, DOM, rede e reload.
22. **Incorporação testada?** Sim, same-site e com RAG substituído; última execução registrada no F06.
23. **Teste mínimo do contexto institucional?** S-12.
24. **Falha real do broker?** Porta fechada, listener mudo e proxy TCP próprios.
25. **Provider sem OpenAI?** Fake roteirizado levantando exceções do SDK.
26. **Retries a verificar?** Embedding transitório, storage, exaustão e republicação.
27. **Idempotência exigida?** `process_document`, `index_document`, Feedback PUT, `index_documents`.
28. **Concorrência real?** Claim, swap, reset, retrieval × swap, A/B simultâneo.
29. **Evitar instabilidade?** Barreiras, Events, `pg_blocking_pids` e deadline sobre condição observável.
30. **Feedback sem romper ownership?** Pela API ou UI do dono; cruzados → 404 com contagens iguais.
31. **Analytics sem publicar?** Gates padrão + F08 de laboratório existente.
32. **BK-021 reutilizáveis?** `test_security_adversarial`, `_abuse`, `_documents`, `_cache_integration`.
33. **Contratos BK-022?** `clarus.events/1`, correlação, um terminal por operação, ausência de conteúdo, fontes fixadas.
34. **Falsos positivos?** §20, SY-05, SY-06, SY-09.
35. **Mocks que eliminam fronteiras?** Sim: `.delay`, `search_chunks` em G01, `answer_question` em Widget e navegador.
36. **Vazamento entre testes?** Fila única, worker encerrado antes do flush, `tmp_path`, Redis dedicado, checagem de resíduo.
37. **Serviços da suíte completa?** PG+pgvector, Redis, Chrome, Node; contêiner F07 para R5 sem a falha conhecida.
38. **Só em certos grupos?** Redis: R3, e R4 quando usar o pipeline. Chrome: R4. Linux: S-43.
39. **Exigem aprovação?** D-01, D-03, D-05, D-06, D-08 a D-15.
40. **Adiáveis?** D-05, D-06, D-09 a D-11, D-13; prefork de D-03.
41. **Infraestrutura mínima?** §28.
42. **Primeiro pacote?** P1.
43. **Fases?** P1 → P2 → P3 → P4.
44. **Arquivos?** §30.
45. **Alterar produção?** Não para testar; possivelmente `production.py` se SY-01 for confirmado e aprovado.
46. **Dependências novas?** Não.
47. **Regressão crítica?** §18.
48. **Produto × ambiente?** §32.
49. **Conclusão técnica?** AC-01 a AC-23 + D-14.
50. **Não comprovado mesmo após o BK-023?** Qualidade e groundedness do modelo real; compatibilidade com a OpenAI; TLS e proxy; múltiplos hosts; carga e DoS; outros navegadores; Redis em cluster ou failover; storage em nuvem; perda definitiva de mensagem; coleta produtiva de logs; certificação temática; e prefork/SIGKILL, se adiado.

**Justificativa da classificação B.** Os frameworks e serviços bastam, mas quatro adaptações localizadas são necessárias:
- worker e fake determinístico reutilizáveis;
- falhas TCP controladas;
- modo RAG real no servidor de navegador;
- preflight fail-closed.

Não é A, porque sem elas T01, T03 e T06 não podem ser provadas. Não é C, porque o navegador já existe e nenhum serviço externo é necessário. Não é D, porque não há impedimento estrutural.

**BK-023 PRE-ANALYSIS RECOMMENDATION: B — TARGETED TEST INFRASTRUCTURE REQUIRED**

```text
BK-023 PRE-ANALYSIS:
COMPLETE

BACKLOG COVERAGE:
MAPPED

EXISTING SYSTEMIC TESTS:
PARTIAL

POSTGRESQL/PGVECTOR TESTING:
AVAILABLE

CELERY/REDIS REAL-WORKER TESTING:
PARTIAL

BROWSER E2E:
AVAILABLE   (RAG substituído; não verificado no HEAD atual)

TENANT A/B SYSTEMIC COVERAGE:
PARTIAL

PRODUCT DECISIONS:
LISTED

READY FOR CODEX:
CONDITIONAL   (P1 após D-01, D-12 e D-15)

BK-023 IMPLEMENTATION:
NOT STARTED

BK-023 INDEPENDENT FINAL REVIEW:
NOT PERFORMED

PRODUCTION AUTHORIZATION:
NOT GRANTED
```

**Analysis completed in read-only mode. No files were modified.**