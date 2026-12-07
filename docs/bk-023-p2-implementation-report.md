# BK-023 — Pacote 2 — Relatório de implementação

Data: 2026-12-02. Escopo exclusivo: T06–T09. A aprovação técnica independente permanece com o Claude Code.

## 1. Executive Summary

Implementados os cenários aplicáveis do P2 reutilizando o P1. Rodada integral: **26 passed, 0 failed/errors/skipped/warnings, 182,81 s**. Oito mutações detectadas por asserções específicas, oito restaurações aprovadas. **Diagnóstico verde não aprova o comportamento do produto:** SY-01 e SY-07 foram confirmados e devolvidos à coordenação, sem correção produtiva. S-43 não foi executado em prefork; solo não estabelece redelivery.

Regressões: **438 casos distintos validados entre perfis**, sem alegar uma rodada ampla única verde. A rodada ampla foi 434 passed/4 failed/7 erros de teardown; os 11 casos afetados passaram no perfil histórico apropriado. X-01 e seu cleanup foram rechecados focalmente.

Repetição final: **26 passed/151,86 s**, sendo 9 controles críticos P2 e 17 testes P1/readiness, zero failed/errors/skipped/warnings. Controles de infraestrutura: 18 unittest, última repetição aprovada em 4,360 s.

Cleanup verificado: zero workers, reservas, fila/cache, banco de teste e mídia; dois contêineres próprios e root temporário removidos. Nove contêineres anteriores preservados.

## 2. Git Baseline

Worktree existente `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD `12a6e3e2b9f8761050918aa1cddc22e2a9bfa04e`. Working tree e staging inicialmente vazios. O diretório inicial `clarus-main` foi usado somente para inspeção; nenhuma edição ocorreu nele.

Preservados os quatro commits: `8b3fc67` infraestrutura/provider; `4e6ca76` pipeline; `bb6902e` isolamento/contexto; `12a6e3e` documentação/evidências. Executados status, branch, rev-parse, log, worktree list, diffs e inventário de não versionados. Nenhuma atualização de branch, staging, commit, push, merge, rebase, PR ou outro worktree. Locks e metadados WSL previamente prunable foram preservados.

Fontes consultadas: briefing, código real, arquitetura de jobs/documentos, infraestrutura e testes P1, relatórios de implementação e duas remediações P1, runbook, testes de provider, processamento, indexação, locks, fencing, jobs, fontes e observabilidade. **Pré-análise integral e relatório autônomo da revisão independente não foram localizados no Git.** Relatos P1 de recebimento histórico em conversa não equivalem a consulta integral nesta sessão. O briefing atual fornece os contratos necessários e o veredito P1 aceito pelo usuário.

## 3. Decisões

Aplicadas D-03 (Redis real/worker subprocesso solo; prefork somente Linux/WSL), D-08 (diagnósticos S-21/S-44) e D-09 (concorrência). Preservadas D-01 (B/C2/D; E fora deste pacote), D-02, D-04, D-07, D-12 e D-15. Nenhum timeout, retry, acknowledgment ou contrato produtivo foi alterado.

## 4. Decisões pendentes

D-05 navegador, D-06 página externa, D-10 analytics, D-11 CI, D-13 evidências definitivas e D-14 encerramento permanecem pendentes. Resumos locais não estabelecem política definitiva de artefatos/JUnit/JSON. D-14 não foi usado para dispensar S-43.

## 5. Infraestrutura

Reutilizados provider, preflight, runner, worker, fixtures A/B, poll, verificadores e runner de mutações do P1. Extensões limitadas a testes:

- Roteiros JSON atômicos por fila/ID, contadores protegidos e exceções reais do SDK. OpenAI 3.39.0 instalado utiliza `httpx2`, já existente nas dependências.
- Portas loopback explicitamente habilitadas para listener silencioso, socket sem listener e proxy TCP próprio. Egresso externo continua bloqueado.
- Captura passiva de publish/postrun/erros de socket e injeção somente em `FileSystemStorage._open` para S-42.
- Worker aceita env adicional explícito; captura de eventos reanexada após bootstrap; logs em append nas reinicializações do mesmo Worker.
- `--fail-fast` opcional; somente em `--regression`, tmp_path aponta para mídia própria e é limpo entre testes após verificar ausência de workers vivos.
- `--native-settings`, somente com `--regression`, executa testes históricos de configuração/guard SDK em config.settings.test, mantendo preflight/rede e guardas de banco. A entrada do runner rejeita reservas de rodada anterior, sem purga automática.
- Adaptador X-01 remove apenas reservas/binding da sua fila exata depois de confirmar worker encerrado. É cleanup de teste, não compensação operacional do produto.
- Runner de mutações existente recebe `--package P2`; default P1 preservado, uma cópia temporária por mutação.

Nenhum domínio foi substituído nos novos cenários. Wrappers de geração/SQL controlam escalonamento e delegam à implementação real.

## 6. Preflight

Docker acessível. Na retomada após interrupção foram confirmados baseline limpa, nenhum arquivo editado e nenhum recurso/worker P2; só então foi criada a dupla desta rodada conforme runbook P1. Os mesmos contêineres foram mantidos durante testes/mutações.

Preflight existente validou IDs imutáveis, labels owner/disposable, imagens, tmpfs, loopback, ausência de mounts persistentes, system_identifier PostgreSQL, Redis run_id/sentinela DB2 e MEDIA_ROOT temporário com owner. Broker DB0, cache DB1, identidade DB2; filas UUID exclusivas. Fake e rede instalados antes de Django/Celery nos subprocessos. Infraestrutura ausente não virou skip. Resumo sem credenciais: [resources.json](bk-023-evidence/p2/resources.json).

## 7. T06

| Cenário | Resultado observado |
|---|---|
| S-20 | Redis transport contra porta local sem listener: conexão recusada real; upload 201, documento PENDING/blob persistidos, attempt 0, zero chunks, task.publish_failed, nenhuma mensagem/worker. Término finito, sem SLA inventado. |
| S-21 | Listener aceita TCP sem responder; upload em processo próprio; watchdog independente encerra somente esse filho. CONFIRMED com observação finita. Repetição final usa Token real e confirma bytes de protocolo recebidos. |
| S-22 | Após falha real, /process/ retorna 202, incrementa generation e publica em Redis; worker processa/indexa. Texto, vetores, posições, fonte e pergunta posterior corretos; nenhuma invocação direta de task para recuperar. |
| S-23 | Fila=1 antes de existir worker; início posterior consome sem republicação. Processamento/indexação completos, generation 0, attempt 1. |
| S-24 | Upload publicado; worker lê Redis real, writer recusado falha especificamente no publish de index_document após processamento. READY sem chunks, publish_failed e zero execução de indexação. index_documents recupera e Chat posterior funciona. |
| S-25 | Índice criado pelo pipeline; worker parado e writer indisponível; cache DB1 funcional. Chat síncrono realiza retrieval/geração/persistência sem publicação Celery. |

S-21 usa APIClient no subprocesso, percorrendo Django/DRF e domínio reais; não é teste de servidor HTTP externo, implantação ou navegador. O TCP do broker é real.

## 8. SY-01

**CONFIRMED, observação finita.** Celery 5.6.3, Kombu 5.6.2, redis-py 6.4.0; transport_options vazio. Na rodada integral, bloqueio durante 8,023 s após aceite TCP, encerrado pelo supervisor; sem HTTP concluído/publish_failed, com documento PENDING/blob commitados e zero chunks.

Uma janela finita não prova duração infinita. O finding é ausência de término/limite efetivo observado, coerente com inspeção do transporte. Nenhum timeout produtivo acrescentado. Método, impacto, alternativas, riscos e decisão estão no [checkpoint técnico separado](bk-023-p2-diagnostic-checkpoint.md). Recuperação /process/ foi executada em S-22 para conexão recusada; não se inventa recuperação executada do mesmo documento silencioso.

## 9. T07

| Cenário | Resultado observado |
|---|---|
| S-30 | Quatro falhas em OpenAI.embeddings.create: timeout/429/401/500. embed_texts → search_chunks → turno → HTTP 503/retrieval_unavailable; USER permanece, nenhuma ASSISTANT/fonte, zero geração. Evento retrieval.embedding failure; pergunta posterior funciona após restaurar roteiro. |
| S-31 | Seis casos em responses.create: timeout/429/500 → 503; 401/incomplete/malformed → 502. Retrieval/seleção reais antes da falha; somente USER, nenhuma ASSISTANT inválida. Nova pergunta após restauração persiste resposta/fontes autorizadas. |
| S-32 | Worker real recebe 401 na indexação: uma tentativa, zero retry, READY/zero chunks, embedding_provider_rejected, recovery=reindex. index_documents e Chat recuperam. |
| S-33 | Geração válida com usage ausente/None: HTTP 201, ASSISTANT/fontes, usage_status=not_returned; nenhum contador fabricado, zero artificial ou custo estimado. |

O módulo unitário P1 test_systemic_provider.py foi preservado. Os novos casos estão em test_systemic_provider_failures.py para não sobrescrevê-lo.

## 10. T08

| Cenário | Resultado observado |
|---|---|
| S-40 | Timeout na primeira tentativa; segundo consumo Celery pausa no SDK para conferir ausência de chunks após falha real. Starts [1,2], mesmo task ID/correlation, um task.retry, publish retries=1 confirmado, outcomes retry/success. Processing attempt continua 1: é distinto do attempt Celery. Índice único e Chat posterior válidos. |
| S-41 | Upload + publicação equivalente de processamento: fila=2, dois consumos, success/obsolete. Duas publicações adicionais equivalentes de indexação também consumidas. Convergência, fencing, generation/attempt e posições corretas. |
| S-42 | OSError na leitura de storage do worker: quatro execuções [1,2,3,4], mesmo ID, três retry e falha terminal. FAILED/storage_unavailable, processing attempt 4, nenhum embedding/chunk; recovery=reprocess terminal distinto dos retries. |
| S-43 | NOT EXECUTED — ENVIRONMENTAL LIMITATION. |
| S-44 | Primeira publicação/execução reais; proxy cortado somente antes da republicação necessária. ConnectionRefusedError, before_publish retries=1 sem after_publish, postrun REJECTED; READY/zero chunks com evento retry/retry. Recuperação por index_documents e Chat. |

Conversation não ganhou idempotência. Perguntas de recuperação são novos turnos legítimos; USERs anteriores permanecem conforme contrato.

## 11. SY-07

**CONFIRMED.** Mesmo task ID tenta retries=1 depois de publicação bem-sucedida. Celery encerra REJECTED sem segunda execução/mensagem pendente; document.indexing informa retry/retry. Não há task.retry/task.failed correspondente ao encerramento. Estado obtido de task_postrun passivo, sem result backend.

Inspeção do Task.retry instalado explica Reject(requeue=False) após falha de apply_async; não houve substituição dessa lógica. Recuperação operacional existente executada. Produto/observabilidade continuam pendentes, com severidade alta para recuperação justificada no [checkpoint](bk-023-p2-diagnostic-checkpoint.md). Nenhuma correção, outbox ou compensação nova.

## 12. S-43

Host Windows; WSL Ubuntu-24.04 disponível, mas /usr/bin/python3 não dispõe de Celery, Kombu, Redis, psycopg, Django, OpenAI, pytest ou pgvector. Ambiente Linux com dependências/identidades D-12 não estabelecido.

Etapa impedida: bootstrap prefork, antes de publicar ou escolher/matar executor. Nenhum filho Linux morto, nenhum redelivery observado, nenhuma simulação solo ou ajuste de visibility timeout. [prefork-environment.json](bk-023-evidence/p2/prefork-environment.json) registra o probe. Não é aprovação, skip silencioso ou dispensa por D-14. Documentação de acks_late não substitui execução.

## 13. T09

| Cenário | Controle e propriedade |
|---|---|
| S-04 | Uploads se encontram em Barrier de before_task_publish, sem barreira quebrada; worker compartilhado. Chats se encontram antes da geração real. B vence busca vetorial sem escopo; documentos/chunks/Conversation/USER/fontes/contexto mantêm tenant correto. Request/correlation distintos e coerentes. |
| S-16 | Índice antigo pelo pipeline; fixture prepara novo processed_text READY mantendo índice antigo commitado. Indexação real em outra conexão pausa antes do INSERT, depois que DELETE retorna. PID distinto/transação aberta verificados. Retrieval vê índice antigo completo; após commit, novo completo/disjunto com vetores/posições corretos. A preparação de source text é fixture, não endpoint produtivo. |
| S-17 | Após retrieval/seleção/input, wrapper passivo pausa antes de generate_text real. /process/ confirma reset commitado/zero chunks antes da liberação. HTTP 201, mesmo input no SDK, fontes históricas e nenhum retrieval tardio. Depois o pipeline consome o reset e retorna a READY. |
| S-18 | Indexação antiga pausa em embedding; reset incrementa generation; conexão independente processa/finaliza attempt novo e indexa. Antiga liberada produz obsolete sem alterar PKs atuais. Worker consome post-commit reais; espera pelo commit final, índice e Chat válidos. |

S-18 compõe os serviços reais até convergência, sem duplicar toda a bateria antiga de locks. Operações diretas desses serviços são nível B; consumo final é C2. Solo não é apresentado como execução paralela de dois processos Celery.

## 14. Snapshot S-17

Timeline: context_captured → reset_committed → generation_resumed. IDs selecionados pertenciam ao índice anterior; API confirmou PENDING/generation 1 e exclusão atual antes de liberar geração. SDK recebeu exatamente o input capturado, houve uma geração e fontes com os mesmos IDs históricos. API pública continua omitindo chunk_ids. Nenhum HTTP 500/vazamento institucional.

M-P2-06 tornou geração dependente da existência atual de chunks após reset; S-17 detectou HTTP incompatível. Isso foi mutação em cópia descartável, não defeito da implementação legítima.

## 15. Mutações

Oito executadas separadamente em cópias temporárias; hashes/exit codes em [mutations.json](bk-023-evidence/p2/mutations.json).

| Mutação | Asserção específica | Restauração |
|---|---|---|
| M-P2-01 retry ignorado | RETRY_NOT_EXECUTED | Passed |
| M-P2-02 escrita parcial | PARTIAL_INDEX_AFTER_FAILURE | Passed |
| M-P2-03 proteção de duplicação neutralizada | DUPLICATE_PROCESSING_NOT_FENCED | Passed |
| M-P2-04 Institution cruzada | CHUNK_INSTITUTION_MISMATCH | Passed |
| M-P2-05 swap sem atomicidade/row lock | PARTIAL_SWAP_VISIBLE | Passed |
| M-P2-06 dependência tardia após reset | SNAPSHOT_RESET_HTTP_FAILURE | Passed |
| M-P2-07 fencing removido | OBSOLETE_INDEX_OVERWROTE_CURRENT | Passed |
| M-P2-08 geração após erro de embedding | GENERATION_AFTER_EMBEDDING_FAILURE | Passed |

Nenhum sobrevivente/não executado entre as oito receitas. M-P2-04 detecta a associação incorreta na validação do índice do fluxo concorrente antes do Chat; não se alega vazamento tardio observado. S-16 foi fortalecido para distinguir transação externa do swap das transações internas do ORM: pausa antes do INSERT após delete() retornar. M-P2-05 e restauração validaram essa versão.

## 16. Regressões

A seleção abrangeu test_jobs, test_jobs_integration, test_embeddings, test_generation, test_document_processing, test_document_processing_api, test_document_processing_concurrency, test_indexing, test_indexing_concurrency, test_conversation_sources, test_observability_ai, test_observability_documents, test_observability_errors e o adaptador test_systemic_regressions.

Rodada ampla: 434 passed, 4 failed, 7 erros de teardown, 287,69 s. Quatro testes exigem broker memory/guard SDK histórico; sete alteram MEDIA_ROOT ao inspecionar settings, incompatível com a guarda sistêmica durante teardown. Rechecagem dos mesmos 11 nodeids em `--regression --native-settings`: 11 passed/2,26 s, zero errors/skips/warnings. Consolidação por nodeid confirma 427 casos com teardown válido na ampla + 11 rechecados = 438 únicos; [regression-consolidation.json](bk-023-evidence/p2/regression-consolidation.json). A rodada ampla vermelha permanece preservada.

Após melhorar o cleanup, X-01 foi novamente executado: 1 passed/11,55 s, seguido de verificação de zero reservas Redis. Não se afirma que a seleção inteira tenha rodado novamente verde em um único perfil.

X-01 executa o corpo original test_X01_request_id_only_real_redis_worker sem editar fonte/worker históricos. Adaptador acrescenta bootstrap de rede/preflight e permite o fake histórico de segunda batch. É regressão histórica, não segundo fake criado para os novos cenários P2.

Todos os 13 casos P1 de pipeline/isolamento/integração e os quatro controles de readiness passaram na repetição final combinada. Ordem P1: integration → isolation → pipeline → readiness. Inclui S-01, S-03 e S-12; S-51/segurança de bootstrap também revalidados pelos 18 unittest. Nenhum finding aprovado do P1 foi reaberto como produto sem evidência nova.

Suíte global completa **não executada**; seleção restrita às fronteiras relacionadas. tests.verify_bk022_sources passou: clarus.capture-source/bk-022/1, SHA256 `9e688e7116c3348fc79ce380069017e0c133b2ad6a6d0b3dd5c7a31c921bb4b6`.

## 17. Privacidade

Verificadas linhas JSON de JsonFormatter, não só caplog. Marcadores em documento/resposta, pergunta, metadata/corpo de erro SDK, exceção e credencial sintética. Varredura da rodada integral: **336 linhas clarus.events/1**, sem marcadores privados ou bk023-synthetic-only. Escopo em [privacy.json](bk-023-evidence/p2/privacy.json). S-30/S-31/S-32/S-42 têm controles focais; X-01 verifica seus próprios marcadores e credenciais.

Traces SDK sintéticos ficam separados dos eventos, em local-only ignorado. Nenhum log bruto, manifesto, senha ou caminho operacional foi publicado.

## 18. Ambiente

Windows; Python 3.13.15; Django 6.1.2; PostgreSQL 18.6; pgvector disponível 0.8.7; Redis server 7.4.11; redis-py 6.4.0; Celery 5.6.3; Kombu 5.6.2; OpenAI 3.39.0.

Perfil normal: Redis/worker solo subprocesso/fake P1. Regressão usa eager quando o teste histórico assim estabelece; jobs integration e X-01 têm Redis/workers reais. Eager não é prova de retry/redelivery real. Audit hook é proteção de rede Python aprovada no P1, não atestado contra código nativo arbitrário. Somente portas loopback próprias adicionais; nenhum cliente OpenAI real.

## 19. Testes e reprodução

Preparação de recursos conforme [runbook P1](bk-023-p1-runbook.txt); manifesto fora do Git. Em PowerShell no worktree:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) backend
python -m unittest tests.test_systemic_preflight tests.test_systemic_provider tests.test_systemic_bootstrap -v
python -m tests.run_systemic --manifest $manifest backend/tests/test_systemic_broker.py backend/tests/test_systemic_provider_failures.py backend/tests/test_systemic_retry.py backend/tests/test_systemic_concurrency.py
python -m tests.run_systemic_mutations --manifest $manifest --package P2
python -m tests.verify_bk022_sources
python -m ruff check .
python -m ruff format --check .
git diff --check
```

Infraestrutura: 18 unittest aprovados/3,765 s; repetição final 18 aprovados/4,360 s, zero skips. Integral P2: 26 passed/182,81 s. Oito exits 1 esperados nas mutações e oito exits 0 restaurados não são 16 testes funcionais novos.

Comando da seleção ampla, com CLARUS_INTEGRATION_BROKER_URL apontando explicitamente para o Redis próprio do manifesto:

```powershell
python -m tests.run_systemic --manifest $manifest --regression backend/tests/test_jobs.py backend/tests/test_jobs_integration.py backend/tests/test_embeddings.py backend/tests/test_generation.py backend/tests/test_document_processing.py backend/tests/test_document_processing_api.py backend/tests/test_document_processing_concurrency.py backend/tests/test_indexing.py backend/tests/test_indexing_concurrency.py backend/tests/test_conversation_sources.py backend/tests/test_observability_ai.py backend/tests/test_observability_documents.py backend/tests/test_observability_errors.py backend/tests/test_systemic_regressions.py
python -m tests.run_systemic --manifest $manifest --regression --native-settings backend/tests/test_jobs.py::test_configuration backend/tests/test_jobs.py::test_publish_requires_json backend/tests/test_jobs.py::test_production_requires_broker backend/tests/test_embeddings.py::test_guard backend/tests/test_embeddings.py::test_production_key backend/tests/test_generation.py::test_offline_guard
python -m tests.run_systemic --manifest $manifest --regression backend/tests/test_systemic_regressions.py
```

Comando da repetição crítica/P1:

```powershell
python -m tests.run_systemic --manifest $manifest --fail-fast backend/tests/test_systemic_concurrency.py backend/tests/test_systemic_retry.py::test_S41_duplicate_processing_and_index_delivery backend/tests/test_systemic_retry.py::test_S40_real_retry_then_success backend/tests/test_systemic_retry.py::test_S44_retry_republication_broker_failure_diagnostic backend/tests/test_systemic_broker.py::test_S21_silent_broker_external_watchdog backend/tests/test_systemic_broker.py::test_S20_real_connection_refused backend/tests/test_systemic_integration.py backend/tests/test_systemic_isolation.py backend/tests/test_systemic_pipeline.py backend/tests/test_systemic_readiness.py
```

Django check: configure/install/preflight, django.setup, call_command('check'), sem settings produtivas. Ruff check/format, Django check e diff check passaram; [checks.json](bk-023-evidence/p2/checks.json).

Histórico vermelho preservado em [runs.json](bk-023-evidence/p2/runs.json):

- Rodada inicial interrompida após falhas do harness; somente processos próprios encerrados; zero unacked e zero conexões antes de remover somente test_bk023. Serviços mantidos.
- Captura perdida após bootstrap, fechamento indevido de pool compartilhado e HTTP 400 por ALLOWED_HOSTS no filho foram falhas de harness, sem aceite diagnóstico.
- Uma coleta falhou por indentação; outra teve 6 passed/1 failed por import httpx em vez de httpx2.
- T07/T08: 15 passed/1 failed por observador esperar task.failed onde Celery usa REJECTED; corrigido para postrun passivo, sem alterar retry.
- T08/T09: 7 passed/1 failed por conferir worker antes do commit final S-18; espera corrigida e focal aprovado.
- Regressão inicial: 79 passed/1 failed por tmp_path/media. Segunda: 173 passed/1 failed/1 error por adaptador Popen interceptar docker inspect no preflight; limitado ao comando Celery pertinente. X-01 focal passou/10,41 s.

Essas falhas não foram classificadas como produto. Os findings produtivos são SY-01/SY-07, separados dos testes funcionais.

## 20. Repetições e resíduos

Última rodada: 26 passed/151,86 s, sem falhas/erros/skips/warnings. Nove controles P2 em ordem diferente e 17 P1/readiness. S-20/S-21/S-40/S-41/S-16/S-17 repetidos, além de S-04/S-18/S-44. S-21 final usa Token real, PID validado, 14 bytes de protocolo recebidos e nenhum byte de resposta. As melhorias finais de instrumentação foram revalidadas nessa rodada; não se presume que o primeiro total de 26 sozinho cubra alterações posteriores.

Uma repetição anterior foi interrompida devido a quatro reservas Redis de duas filas X-01 históricas após encerramento dos workers. Isso contaminava a guarda global de ack/teardown. Processos próprios foram encerrados; banco sem conexões e recurso descartável revalidados; somente registros comprovadamente próprios removidos. [residual-recovery.json](bk-023-evidence/p2/residual-recovery.json) registra a intervenção. A causa detalhada do acknowledgment histórico não foi estabelecida como defeito de produto. O adaptador agora limpa a fila exata após parar seu worker, e o runner rejeita resíduos na entrada sem apagá-los. A rodada interrompida não conta como estabilidade aprovada.

Não foi implementado S-52 completo. Repetições e restaurações são provas focais, sem política global de ordem/ambientes.

[cleanup.json](bk-023-evidence/p2/cleanup.json): zero workers observados; contextos de listeners/proxies encerrados e processos donos finalizados; unacked/unacked_index zero; DB0/DB1 vazios; test_bk023 inexistente e sem conexões; mídia vazia. Um binding exato X-01 remanescente da rodada histórica foi removido após preflight, sem flush genérico. Propriedade de cada contêiner revalidada imediatamente antes de remover somente os dois IDs próprios. Root temporário validado por caminho absoluto/owner/ausência de symlinks e removido. Os nove contêineres anteriores continuam preservados.

Traces sintéticos originais foram arquivados em local-only/p2-synthetic-traces-final.zip, ignorado pelo Git, sem manifesto/owner/mídia. O manifesto temporário foi destruído com o root; reprodução futura exige recursos novos conforme runbook, não reutilização de identidades históricas. Nenhum Redis compartilhado foi limpo e nenhuma conexão OpenAI real foi realizada.

## 21. Findings

| Finding | Tipo | Estado |
|---|---|---|
| SY-01 | Produto/disponibilidade: publish bloqueado na janela finita | CONFIRMED; severidade alta justificada no checkpoint; decisão, sem correção |
| SY-07 | Produto/operabilidade: retry/retry sem entrega; REJECTED | CONFIRMED; severidade alta para recuperação; recuperação operacional executada; decisão separada |
| S-43 | Ambiental/cobertura | NOT EXECUTED; D-14 pendente |
| Captura/pool/SDK/mídia/X-01/espera S-18 | Harness | Corrigidos/revalidados; histórico preservado |

S-17 legítimo não mostrou defeito. Mutações não são defeitos da baseline.

## 22. Contratos preservados

Nenhum arquivo produtivo, modelo, migration, endpoint, base.py, production.py, política Celery ou widget_browser_server.py alterado. Nenhum P3/P4, navegador, analytics ou CI iniciado. Preservados RBAC, tenant/assistant isolation, ownership, limites/throttles, fontes BK-020, BK-021, clarus.events/1 e bk-022/1.

At-least-once, fencing/atomic swap, retry e Conversation não idempotente continuam conforme produto. Recuperação somente pelos mecanismos existentes /process/ e index_documents.

## 23. Arquivos

Todos os arquivos de código abaixo pertencem a backend/tests:

| Arquivo/grupo | Motivo |
|---|---|
| test_systemic_broker.py | T06 e watchdog |
| test_systemic_provider_failures.py | T07, preservando módulo unitário P1 |
| test_systemic_retry.py | T08 e S-44 |
| test_systemic_concurrency.py | T09 e PostgreSQL/interleavings |
| systemic_p2_support.py | TCP, roteiros, gates, captura de transporte/storage e resumos |
| systemic_p2_http.py | Operação bloqueável em subprocesso |
| systemic_p2_mutations.py | Receitas para runner existente |
| systemic_x01_bootstrap.py / test_systemic_regressions.py | Adaptador X-01 sem editar fontes protegidas |
| systemic_provider.py | Roteiros no fake existente/portas loopback explícitas |
| systemic_worker.py | Instrumentação P2 opcional, solo padrão preservado |
| systemic_fixtures.py | Env adicional, captura após bootstrap e append de logs |
| run_systemic.py | Fail-fast opcional e mídia no perfil regression |
| run_systemic_mutations.py | Seleção P1/P2, logs P2 brutos local-only |
| Relatório/checkpoint/evidence/p2 | Evidências sanitizadas e pendências |

Relatórios/evidências P1 existentes preservados. Cópias temporárias removidas por TemporaryDirectory. Logs novos originais em local-only ignorado.

## 24. Critérios de aceite

| AC-P2 | Estado | Evidência/limite |
|---|---|---|
| 01 | Atendido | HEAD preservado |
| 02 | Atendido | Quatro commits intactos |
| 03 | Atendido | Preflight preservado/controles |
| 04 | Atendido | PG/pgvector/Redis próprios |
| 05 | Atendido | SDK fake/egresso bloqueado |
| 06 | Atendido | S-20 real |
| 07 | Atendido | S-21 listener/watchdog |
| 08 | Atendido | SY-01 classificado; produto não aprovado |
| 09 | Atendido | S-22 recuperação via API |
| 10 | Atendido | S-23 publicação antes do worker |
| 11 | Atendido | S-24 segundo publish/READY/reindex |
| 12 | Atendido | S-25 cache distinto funcional |
| 13 | Atendido | S-30 quatro erros SDK |
| 14 | Atendido | S-31 503/502/recuperação |
| 15 | Atendido | S-32 worker/401 sem retry |
| 16 | Atendido | S-33 usage not_returned |
| 17 | Atendido | S-40 retry efetivo |
| 18 | Atendido | S-41 duplicação consumida |
| 19 | Atendido | S-42 quatro execuções |
| 20 | Bloqueado por ambiente | S-43 documentado, redelivery não aprovado |
| 21 | Atendido | S-44 diagnóstico real |
| 22 | Atendido | SY-07 classificado; produto não aprovado |
| 23 | Atendido | S-04 sobreposição/isolamento |
| 24 | Atendido | S-16 snapshot/transações |
| 25 | Atendido | S-17 corrida/snapshot |
| 26 | Atendido | S-18 convergência |
| 27 | Atendido | Oito mutações/restaurações |
| 28 | Atendido | Contratos históricos/regressões |
| 29 | Atendido | 13 P1 + 4 readiness e controles S-51/worker |
| 30 | Atendido | Diagnóstico distinto da conformidade |
| 31 | Atendido | Nenhuma produção alterada |
| 32 | Atendido | Sem P3/P4 |
| 33 | Atendido | Cleanup final verificado; resíduos históricos documentados |
| 34 | Atendido | Sem staging/commit/push |
| 35 | Atendido | Relatório/evidência para revisão; findings ainda afetam aceite |

Tasks afetadas por SY-01/SY-07 permanecem **pendentes de decisão**, mesmo com experimento implementado.

Auditoria de falsos positivos nos 35 itens do briefing:

1 Sim: conexão recusada. 2 Sim: listener real. 3 Sim: supervisor externo. 4 Sim: somente filho criado. 5 Não: timeout produtivo não alterado.
6 Sim: recuperação Redis. 7 Sim: fila antes do worker. 8 Sim: falha no publish de indexação. 9 Sim: cache funcional.
10 Sim: erro na classe SDK. 11 Não: nenhum mock indevido de search_chunks. 12 Não: answer_question não substituído.
13 Sim: ASSISTANT inválida ausente. 14 Sim: S-32 worker real. 15 Sim: ausente distinto de zero.
16 Sim: retry Celery real. 17 Sim: duplicação publicada/consumida. 18 Sim: limite respeitado.
19 Não: prefork não executado. 20 Não: redelivery não observado; limitação explícita.
21 Sim: falha especificamente na republicação. 22 Sim: SY-01 com janela finita. 23 Sim: SY-07 com transporte/postrun/DB.
24 Sim: barreiras comprovam sobreposição. 25 Sim: conexões distintas/transação real.
26 Sim: reset entre snapshot e geração. 27 Sim: input/fontes preservados. 28 Sim: serviços reais concorrentes.
29 Não: erros de harness inválidos não compõem aceite. 30 Não: nenhum worker alheio encerrado. 31 Não: nenhum Redis compartilhado limpo.
32 Não nos eventos verificados; traces sintéticos locais separados. 33 Não: infraestrutura não virou skip.
34 Não: contratos produtivos não alterados. 35 Sim: commits P1 intactos.

## 25. Git final

Branch e HEAD preservados conforme baseline; staging vazio. Somente cinco arquivos rastreados de backend/tests modificados e os novos testes/helpers/documentação/evidências declarados. Zero diff de produção, settings, requisitos ou pyproject; quatro commits P1 ancestrais intactos. Nenhuma cópia temporária de mutação permaneceu.

clarus-main e clarus-bk022 limpos; HEADs de todos os worktrees protegidos continuam iguais aos da inspeção inicial. Clarus apresenta alterações locais em arquivos de avaliação, não editados por esta implementação. Seu status detalhado inicial não foi capturado: origem/momento não determinados, sem alegação de limpeza anterior. Caminhos relativos observados constam em git-final.json; nenhuma tentativa de descarte/correção/staging nesses arquivos.

Inventário/preservação em git-final.json. Identidade Git não alterada; nenhuma operação de autoria/coautoria.

## 26. Status

**BK-023 P2 PARTIAL — REMAINING ISSUES**

Implementação/evidências aplicáveis preparadas para revisão independente. Aceite depende de decisão sobre SY-01/SY-07 e tratamento formal da cobertura S-43/D-14. Nenhum ponto foi normalizado por correção produtiva ou enfraquecimento de asserção.
