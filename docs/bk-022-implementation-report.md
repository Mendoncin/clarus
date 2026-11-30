# BK-022 — Observabilidade: relatório de implementação

Execução contínua A → B → C → D. Documento técnico de revisão; não representa autorização de deploy nem atestação de CI. Retomada guiada pelo checkpoint independente F-01–F-14/ENV-01, fornecido pelo responsável no diálogo. As aprovações explícitas de F-01 e base.py foram incorporadas; resultados novos usam diretórios próprios.

## 1. Executive Summary

Implementadas e corrigidas as fases A → B → C → D e todas as tasks T01–T11. F-01 e base.py foram aprovados explicitamente pelo responsável; as condições técnicas foram verificadas. As correções F-02–F-12 passaram em testes específicos e na global LF. F-13 teve as sete mutações sobreviventes detectadas, junto das sete originais. F-14 inclui diretórios separados, correção das afirmações de aceite e higiene rastreável das evidências; a higiene e a limpeza só foram executadas no encerramento documental, após a revisão (§29).

Gate final: **351 passed**. Global LF: **5039 passed, 1 failed, 66 skipped, 4 deselected**, fontes/fixtures 521/521 inalteradas. A única falha é ambiental e reproduzida na baseline: restauração F07 chama contêiner fixo parado. Complementos: **4 integration passed, 65 PostgreSQL passed, 224 JavaScript passed, 14/14 mutações detectadas**. Nenhuma regressão BK-022 conhecida permanece.

X-01 foi aprovado com HTTP via Django client, Redis, worker em subprocesso separado e provider fake, reconstruindo quatro tentativas somente pelo X-Request-ID. Histórico BK-020/BK-021 preservado; novo contrato estático BK-022 separado, presente no commit `13816e8`. Não há nova dependência, migration, tabela, endpoint, dashboard ou plataforma externa.

A revisão técnica independente concluiu **APPROVED WITH DOCUMENTED LIMITATIONS**, sem finding bloqueante de código. Código, testes e contrato estão em quatro commits locais (§33); a documentação aguarda conferência final e um quinto commit. Não há CI executada, push, PR ou observabilidade produtiva implantada ou autorizada.

Resultados **relatados pela revisão**, não contados como execução própria: gate ampliado 392 passed; gate final em clone limpo dos commits 351 passed; JavaScript 224 passed; verificador de contratos OK em Windows e Linux (WSL); 17 mutações novas, 15 detectadas e 2 sobreviventes; 24 sondas do checkpoint, 20 passam e 4 falham, sem defeito bloqueante segundo a revisão. Uma mutação sobrevivente não muda comportamento; a outra é a primeira lacuna abaixo. A global (5039/1/66/4) foi aceita pela revisão por exame das evidências, sem repetição.

Limitações não bloqueantes apontadas pela revisão, sem correção nesta rodada:

| Severidade | Limitação |
| --- | --- |
| Baixa | Sem teste para o bind de institution em `IntegrationSessionAuthentication`; para mensagens, o turno refaz o bind |
| Baixa | Interrupção **durante** `mark_failed` registra `failure` em vez de `unknown`; nunca registra sucesso |
| Baixa | Nome de classe de exceção inválido ou longo demais omite `exception_type` |
| Informativa | O teste EF06 no Windows depende do Git do WSL, o que já ocorria antes |
| Informativa | O workflow em `.github/` é o primeiro do repositório e rodará no primeiro push |

Não verificados: prefork/SIGKILL em Linux, GitHub Actions, OpenAI real, criação de symlink no Windows e infraestrutura produtiva.

## 2. Git Baseline

- Worktree autorizado: `clarus-bk022`; branch `feat/bk-022-observability`.
- HEAD inicial: `83da0fc322807b1604d8a1361a07b60967dbd779`, merge PR #20 do BK-021.
- BK-021: `b913b03e4a043fdc5865bd44da98366860f031ec`, objeto commit disponível e ancestral de HEAD (exit 0).
- `main` local: `fcddd912a561fbf76ceaf1c25970c4b4c91d4db4`; `origin/main` local: `83da0fc`. A consulta remota `ls-remote` falhou por ausência de credencial; não se afirma atualização remota.
- Inspeção inicial: nenhuma alteração staged, unstaged ou untracked. Não foram descartadas alterações preexistentes.
- `.git` contém caminho Windows. Consultas WSL usam GIT_DIR/GIT_WORK_TREE explícitos. Nenhum metadado foi reparado ou podado; avisos de worktree “prunable” por caminhos Windows não autorizam prune.
- A pré-análise completa foi recebida do usuário durante a execução; inicialmente estavam disponíveis decisões/matrizes da missão. Leituras inferidas não foram tratadas como testes executados.

## 3. Decisões aprovadas

| Decisão | Aplicação |
| --- | --- |
| D-01 | logging padrão, JSON por linha em stderr; stdout legado preservado |
| D-02 | UUID4 de servidor, header de resposta, correlação causal Celery e reset |
| D-03 | terminais úteis, enums/allowlist, erros sem mensagem bruta |
| D-08 | instituição do backend autorizado; sem pessoa/Conversation/conteúdo |
| D-09 | agregação reutilizável JSONL e SELECT-only documental, sem registry global |
| D-10 | somente usage real do SDK por chamada, desconhecido sem zero/custo |
| D-11 | relógio monotônico local, fila separada, sem soma de tempos aninhados |
| D-12 | emissão fail-open, degradação independente sem recursão |
| D-16 | BK-021 imutável no Git, novo inventário separado `bk-022/1` |

## 4. Decisões pendentes

D-04/D-15 (ferramenta/tracing), D-05 (coleta/armazenamento), D-06 (retenção), D-07 (política operacional definitiva), D-13 (alertas) e D-14-OBS (overhead aceitável). F-01 e a manutenção de base.py foram explicitamente aprovados pelo responsável, com as condições do complemento de aprovação; não são pendências de autorização. Não foram implementados retenção de 30 dias, alertas, thresholds ou SLOs. A documentação restringe o uso pretendido a operadores da plataforma; não comprova ACL produtiva provisionada.

## 5. Arquitetura

Instrumentação → contexto local → `events.emit` → validação/formatter → stderr JSONL → coleta externa pendente → consulta/agregação finita. O pacote não importa modelos de domínio na inicialização. Domínio autorizado estabelece instituição depois da autenticação; worker recarrega Document.

`events.py` contém contrato, tipos, enums, IDs, contexto e emissão segura. `formatting.py` trata loggers próprios/terceiros e falhas de escrita. Middleware e sinal Django capturam um terminal HTTP. Sinais Celery transportam IDs causais e timestamp, sem instituição. Helpers pequenos medem provider, pipeline e turno sem mudar assinaturas públicas.

Diferença frente à pré-análise: a configuração foi ligada em `base.py`, ampliando o fechamento de fontes. A verificação dos 43 arquivos históricos foi executada nos objetos Git antes da instrumentação dos pipelines da Fase C. A primeira edição de `base.py` na Fase A precedeu essa execução; a ordem documental recomendada não foi integralmente seguida para esse arquivo. Manifesto, hashes e bytes históricos BK-021 permaneceram imutáveis. A nova guarda cobre o fechamento efetivo ampliado. A manutenção dessa escolha em base.py foi posteriormente **aprovada com condições**: import absoluto compatível com runpy, settings e regressões BK-020/BK-021. O import foi corrigido e as verificações permanecem separadas das evidências históricas.

## 6. Fase A

T01/T02 e fundação T11: JSON, allowlist, stderr, IDs, contexto, sanitização, sinais e fail-open. Gate com processo separado/Redis: **14 passed em 16,43 s** ([log](bk-022-evidence/phase-a-cross-process.txt)).

Evidências anteriores preservadas: 12 passed/1 failed por captura removida na reconfiguração do worker; corrigida com 13 passed. Uma invocação teve 13 passed/1 skipped porque variável WSL não foi herdada pelo Python Windows; runner explícito corrigiu o ambiente. Não se usa essa execução incompleta como prova de propagação.

## 7. Fase B

T03/T04: HTTP 500, taxonomia, dependências, throttle e ciclo de jobs. Gate: **53 passed em 27,69 s** ([log](bk-022-evidence/phase-b-corrected.txt)), incluindo Redis e falha de publicação.

Rodadas anteriores: 2 failed/50 passed/1 skipped e 2 failed/51 passed, vinculadas ao isolamento de current app Celery no harness; corrigidas sem relaxar semântica de produção. Retry não é falha definitiva; sucesso técnico da task não substitui o resultado do documento.

## 8. Fase C

T05–T09: etapas documentais, provider/usage por chamada, durações e turno comum. Regressão corrigida: **778 passed em 75,63 s** ([log](bk-022-evidence/phase-c-regression-corrected.txt)). Gate focado, incluindo contratos e AccountedClient: **451 passed em 449,41 s** ([log](bk-022-evidence/phase-c-focused-gate.txt)).

O log da regressão inicial (93 failed/667 passed/9 errors) está resumido no repositório, com o hash do original (§29). Falhas preservadas: 2 failed/406 passed em atributos legados de HTTP 408/409; 93 failed/667 passed/9 errors pelo acesso incorreto a `credential.institution_id`, corrigido para `credential.integration.institution_id`. Primeiro gate: 5 failed/345 passed porque a guarda detectou formatter alterado após o inventário de trabalho. Atualizado somente o candidato BK-022, com nova verificação positiva/negativa.

Uma tentativa mais ampla do gate C foi interrompida e reagendada para a suíte global, após execução prolongada sem resumo final. Não é contada como aprovada nem como suíte global concluída ([registro](bk-022-evidence/phase-c-broad-interrupted.json)). Nenhum teste desse conjunto foi removido da seleção global final.

## 9. Fase D

T10 e consolidação T11: M-01–M-11, agregação determinística, cobertura, deduplicação, fontes confiáveis, auditoria final JSON, runbook, X-01 e mutações.

Primeiro teste de métricas: 9 passed/2 failed por expectativa de histograma combinando outcomes e fixture com argumento duplicado. As asserções/fixtures foram corrigidas, sem ocultar defeito da implementação. X-01 inicial com métricas: **12 passed em 19,39 s**. Consolidação: **373 passed em 165,31 s**. Gate final, após os últimos ajustes de publicação/metadata/contrato: **292 passed em 152,24 s**, incluindo worker Redis separado e X-01 ([log](bk-022-evidence/phase-d-gate.txt)).

## 10. Matriz T01–T11

Situação final de implementação e evidência local; a coluna não equivale a aprovação produtiva.

| Task | Entrega | Verificação final | Situação/limite |
| --- | --- | --- | --- |
| T01 | JSONL stderr, schema/allowlist, filtros e falhas de logging | A/I, F02/F05/F06/F12; gate351 e global | Concluída tecnicamente |
| T02 | UUID4, HTTP/Celery/command correlation e limpeza | B, F01/F10; Redis real/X01/MU01–02 | Concluída tecnicamente |
| T03 | HTTP500 único, banco/cache/rede/storage/throttle | C, F07/F08; production subprocess/global | Concluída tecnicamente |
| T04 | publicação, retry, terminais/revogação, limites reais | D, F11; worker/Redis/X01/MU08/MU11/MU13 | Concluída; prefork/SIGKILL real não verificado |
| T05 | estágios documentais, duração, fencing, recuperação | E, F03/F04; interrupções/ORM/global/X01 | Concluída tecnicamente |
| T06 | provider.call por create, oito categorias | F; fakes/AccountedClient/global | Concluída tecnicamente |
| T07 | relógio monotônico e fila separada | G07; relógio3/7ms, benchmark/MU08/MU14 | Concluída; overhead produtivo pendente |
| T08 | usage reportado/ausente/inválido/desconhecido | F/K; MU03 e X01 known68/unknown4 | Concluída tecnicamente |
| T09 | turno comum, fallback/erro/persistência | G/F09; três canais/MU04/MU07/global | Concluída tecnicamente |
| T10 | M01–11, histogramas, cobertura, SELECT-only | K/command/M11; global e auditoria labels | Concluída tecnicamente |
| T11 | fonte institucional backend, isolamento e privacidade | H; MU05/06/09/10/12/13, finalJSON/X01 | Concluída; ACL/retenção de infraestrutura pendentes |

## 11. Eventos

Contrato `clarus.events/1`: schema/UTC ts/level/event/component/outcome/service obrigatórios. IDs e campos opcionais têm tipos e vocabulários fechados; nulos são omitidos, strings técnicas são limitadas, campos desconhecidos descartados e leitura de JSONL inválido rejeitada. `event_id` permite deduplicação técnica. Campos de consumo são aceitos somente em `provider.call` com usage reportado.

Terminais principais: `http.request`, `task.*`, `document.processing`, `document.indexing`, `provider.call`, `rag.turn`; diagnóstico mínimo `retrieval.embedding`, `retrieval.search`, `rag.retrieval`, `storage.failure`, `throttle.denied`, `telemetry.degraded`. Nomes equivalentes aos recomendados foram usados com enums fechados. Não há evento por chunk.

Stacks contêm somente arquivo técnico relativo/linha/função, sem mensagem, locals, código-fonte ou path privado; frames externos usam marcador técnico. Causas são percorridas com limite. Mensagens/args/request de LogRecord nunca são serializados. Atributos legados necessários a caplog continuam no registro quando exigidos; não atravessam a allowlist para a saída JSON.

## 12. Correlação

UUID4 de servidor em todo request; X-Request-ID do cliente ignorado, sem ID novo no body/OpenAPI. Raiz causal igual ao request_id. Celery usa header `clarus_correlation_id`, sem substituir o correlation_id nativo; também propaga request_id técnico quando existe. Headers de instituição são removidos/ignorados.

Retry conserva task_id e correlação, attempt=retries+1; task encadeada recebe outro task_id e mantém causalidade. Headers ausentes/inválidos geram nova raiz com origem task, sem inventar request HTTP. Contexto é resetado em finally/postrun; concorrência com barreira e reutilização do worker foram testadas. Comandos geram correlação própria, preservando stdout.

## 13. HTTP

`got_request_exception` captura a stack antes da conversão Django; middleware emite exatamente um terminal útil. 4xx esperados são INFO; 503 WARNING; 500/502 ERROR. Classificação separa client_error/access_denied/conflict/throttled/dependency_unavailable/dependency_failed/internal_error. O teste de subprocess usa settings de produção, DEBUG=False, sem AdminEmailHandler.

Banco registra sqlstate técnico quando disponível, sem SQL/parâmetros/DETAIL; cache falhando não recebe fallback de disponibilidade novo; storage não revela key/nome/path. Throttle contém scope aprovado, sem IP/token/cache key. O middleware não resolve request.user lazy nem provoca autenticação antecipada. Duração HTTP termina na resposta/abertura do stream, sem afirmar download completo de FileResponse ou latência de navegador.

## 14. Jobs

Publicação/início/retry/sucesso/falha/rejeição têm eventos distintos. Política original de três retries, backoff/jitter e até quatro tentativas mantida. Publicação bem-sucedida registra task_id; falha antes de conhecê-lo o omite. Publicação de filho nunca herda o ID do pai como ID do filho. IDs documentais confiáveis ficam disponíveis já na publicação.

Callbacks robust preservam a transação e não duplicam a falha do publicador. Args/kwargs/retorno não são emitidos. Queue delay é medido separadamente por relógio de parede quando válido; ETA/retry/redelivery e valores negativos não são tratados como espera inicial confiável.

O erro de celery.app.trace é suprimido no logger/handler porque task.failed já é a fonte primária. Revogação produz task.revoked/INFO e não é sucesso nem falha executada. Limites de tentativa derivam da task/política existente, sem literal 4 no domínio. Sinais de falha no pai e revogação não herdam contexto de outra task. Receiver de worker_lost foi verificado com evidência disponível no processo pai e reconstrução pelo task_id. **Morte real via SIGKILL em Linux/prefork não foi executada** no ambiente Windows/solo. Não se promete recuperar contexto que morreu no filho.

## 15. Documentos

Processamento: claim/read/extract/normalize/chunk_check/finalize. Indexação: claim/index_chunk/embed/index_write. Um terminal contém duração total/etapas, failed_stage, generation/attempt de negócio, instituição do Document, código e recovery. Reprocessamento e execução obsoleta se distinguem de retry/falha. Fencing que recusa atualização de geração antiga produz obsolete.

Limites de 2.000.000 caracteres, 500 páginas e 1.500 chunks, cleanup, atomicidade, locks, estados e retries preservados. READY sem chunks após falha de indexação permanece representável; erro documental permanente pode marcar FAILED e terminar task SUCCESS. Comando síncrono transitório não afirma retry agendado. Recovery orienta retry/reprocess/reindex/correct_file conforme caminho existente, sem máquina de recuperação nova. Interrupções SystemExit/KeyboardInterrupt propagam e geram desfecho unknown/interrupted, preservando o estado efetivamente persistido. Se mark_failed também falhar, state_update_failed e o tipo técnico secundário ficam no terminal, mantendo a exceção primária.

## 16. Providers

Somente fronteiras efetivas `embed_texts`/`generate_text`, uma observação por `.create`, sem raw-response hooks, abstração multiprovider, alteração de assinatura ou SDK retry. Modelos e exceções públicas permanecem. Fakes e AccountedClient continuam compatíveis.

Categorias verificadas: timeout, connection, rate_limited, auth, rejected, server_error, invalid_response e incomplete. Unknown permanece quando não há classificação segura. Status e provider_request_id são incluídos somente quando técnicos/disponíveis. Sem prompt, resposta, embedding, chunks, body ou headers do SDK.

## 17. Usage

- reported: valores inteiros não negativos efetivamente retornados pelo SDK.
- not_returned: resposta sem usage; invalid: usage fornecido mas inválido.
- unknown: chamada pode ter consumido tokens sem medição confiável; não vira zero.
- not_called: diagnóstico superior da operação generation, sem provider.call fictício; embedding da pergunta pode ter sua própria chamada.

Embeddings capturam prompt/total; geração input/output/total e detalhes opcionais reportados. Resposta incompleta/inválida mantém usage válido. Cada chamada/batch/retry efetivo tem call_id próprio. Tokens só são agregados de provider.call; não reaparecem em rag.turn/document/task. Não somar kinds de detalhe ao total como se fossem consumo adicional. Sem dinheiro, estimador ou preços.

## 18. RAG

`_run_turn` cobre Chat, Widget e Integração com fonte institucional já autorizada. `rag.turn` é emitido após persistência da resposta ou com falha e etapa corretas. answered/no_candidates/below_threshold/context_budget são separados de invalid_score/retrieval_failed/generation_unavailable/generation_failed/persistence_failed. Falha de cota/cache anterior à persistência também é identificada.

Embedding da pergunta, SQL pgvector, seleção, geração e persistência são distinguíveis. Falha de persistência após consumo não vira sucesso de turno. Falha de embedding identifica failed_stage=embedding; resposta entregue continua answered mesmo com candidato inválido descartado (anomaly_code=invalid_score); Assistant inativo é conflict/INFO. Interrupção nunca é inferida como answered. Seams search_chunks/generate_text, mensagens USER/ASSISTANT, contratos dos canais, segurança e taxonomia pública foram preservados. O antigo diagnóstico RAG mantém atributos caplog seguros; removida redundância do Chat com Conversation ID.

## 19. Métricas

| ID | Séries implementadas | Origem |
| --- | --- | --- |
| M-01 | http_requests_total | http.request |
| M-02 | http_duration | http.request |
| M-03 | task_outcomes_total | terminais/retry Celery |
| M-04 | task_duration, task_queue_delay | eventos Celery |
| M-05 | provider_calls_total, provider_duration | provider.call |
| M-06 | rag_turns_total, rag_duration | rag.turn |
| M-07 | document_outcomes_total, document_duration | document.* |
| M-08 | tokens_reported_total | somente usage reported |
| M-09 | usage_unknown_calls_total e coverage | status não reportado/chamadas observadas |
| M-10 | throttle_denied_total | throttle.denied |
| M-11 | documents_backlog | SELECT-only atual + evidência documental do input |

Agregador reutilizável e comando `operational_metrics` leem um lote JSONL finito e escrevem um JSON em stdout. Não há registry global, tabela ou persistência. Labels fechados recusam instituição/documento/assistant/request/task/call ID. Rotas são agrupadas em conjuntos fixos.

Histogramas cumulativos ms: 1/5/10/25/50/100/250/500/1000/2500/5000/10000/30000/60000/120000/+Inf, com count/sum/min/max. Sem SLO. Deduplicação por call_id/event_id e fallback limitado task/attempt/event, preservando novas chamadas/retries/redeliveries conhecidas. Duplicata conflitante, linha truncada, schema/label inválido e lacunas inferíveis têm contadores explícitos. Completude é sempre unknown/observed_only, não uma garantia de ausência de perda.

M-11 distingue PENDING sem arquivo/com arquivo/sem início observado, PROCESSING/potencialmente preso, READY/sem chunks atuais e FAILED; usa threshold documental existente e geração observada, sem modificar estado. `--backlog` é snapshot global do banco mesmo quando `--request-id` filtra métricas de eventos. Banco indisponível retorna unavailable, sem fabricar zero.

## 20. Privacidade

| Fluxo | Fonte institucional confiável |
| --- | --- |
| API administrativa | usuário autenticado autorizado, após DRF/permissão |
| Chat | Conversation autorizada |
| Widget | WidgetSession validada |
| Integração | sessão/credencial e sua Integration verificada |
| Worker | Document recarregado do banco |
| Retrieval/provider | Assistant autorizado/contexto de domínio |

Auditoria dos 20 itens da missão, sobre **saída JSON final executada**, não sobre operação produtiva externa:

| # | Pergunta | Resultado/evidência |
| --- | --- | --- |
| 1 | Prompt em log? | Não encontrado; H07/H08, F/G parametrizados |
| 2 | Resposta? | Não encontrada; testes de geração/persistência e benchmark |
| 3 | Texto documental? | Não encontrado; E02–05 e X-01 |
| 4 | Nome de documento? | Não encontrado; storage/documentos com marcadores |
| 5 | Credenciais? | Não encontradas; headers/SDK fake/allowlist |
| 6 | IP/e-mail? | Não encontrados; H07/H08 e scopes sem identidade |
| 7 | Headers/body? | Não encontrados; somente IDs técnicos selecionados |
| 8 | SQL/parâmetros? | Não encontrados; teste DETAIL/sqlstate e final JSON |
| 9 | Mensagem bruta de exceção? | Não encontrada; formatter e mutação MU-05 |
| 10 | Args de task? | Não encontrados; worker real e allowlist |
| 11 | Instituição veio do cliente? | Não; fontes acima e MU-06 detectada |
| 12 | Contexto herdado entre tenants? | Não observado; barreira A/B, reset e X-01 concorrente |
| 13 | ID do cliente aceito internamente? | Não; UUID válido/forjado e MU-02 detectada |
| 14 | Evento bypassou allowlist? | Não observado; validação/emissão/format final testadas |
| 15 | Terceiro emitiu texto não sanitizado? | Não no handler configurado; A03/A06/H07 |
| 16 | Institution em label? | Não; K03 rejeita |
| 17 | Request/task ID em label? | Não; K03 rejeita |
| 18 | Endpoint novo de telemetria? | Não; H09 Resolver404, inspeção URLconf |
| 19 | Admin institucional acessa logs exatos por API nova? | Não há tal API/capacidade criada. ACL do coletor produtivo não verificada |
| 20 | Falha de telemetria derruba domínio? | Exceções de emitter/formatter/handler não; I01/I02. Sink bloqueado ainda pode bloquear escrita síncrona |

Logs operacionais exatos são destinados a operadores autorizados, sem alimentação do painel institucional/BK-019. Isso é limite de uso e de superfície da aplicação, não atestação da futura infraestrutura de acesso. Logs de proxy/WSGI externos e handlers adicionados por implantação permanecem dependências não verificadas.

## 21. X-01

**Aprovado na retomada**, com HTTP via Django client, PostgreSQL/pgvector, Redis e worker Celery em subprocesso separado (não eager). Tasks documentais reais; somente provider e dados são sintéticos. B realizou 12 operações HTTP em paralelo e indexou seu documento. Não se afirma teste TCP de WSGI produtivo.

Captura efetivamente emitida: [gate/x01.jsonl](bk-022-evidence/remediation-01/gate/x01.jsonl); [resultado](bk-022-evidence/remediation-01/gate/x01-result.json); [auditoria final JSON](bk-022-evidence/remediation-01/gate/privacy-audit.json). A cadeia é reconstruída recebendo **somente** X-Request-ID `772689fc-e120-4554-9b46-6a8e2b9fbba1`. Task IDs são derivados dos eventos, nunca fornecidos ao mecanismo.

Evidência: processamento e indexação correlacionados; tentativas 1/2/3/4, três retries e falha definitiva; failed_stage=embed; rate_limited; recovery=reindex. Estado A: READY, zero chunks. Oito chamadas efetivas ao SDK fake: quatro reported, quatro unknown; 68 tokens totais conhecidos, cobertura 50% das chamadas observadas. Não há zero imputado, fallback artificial ou mudança de estados.

Auditoria de 50 linhas finais: 50 válidas; 29 na cadeia; uma única instituição atribuída na cadeia e duas na captura completa; nenhum marcador sensível/campo proibido/label de alta cardinalidade. **Um ERROR Celery, task.failed; zero ERROR nativo duplicado.** Os eventos sem instituição anterior à autorização não recebem atribuição inventada.

A captura histórica anterior continua preservada em x01.jsonl/x01-result.json e x01-<request_id>.jsonl. Ela demonstrava correlação/retries, mas continha a duplicação Celery corrigida em F-11; não é usada como evidência dessa correção.

## 22. Findings OB-01–OB-18

| ID/prioridade | Causa/task | Alteração | Teste/evidência | Status e residual |
| --- | --- | --- | --- | --- |
| OB-01 Alta | 500 invisível, T01/T03 | terminal HTTP+got_request_exception | A05 subprocess production/C04 | Resolvido localmente; coleta produtiva pendente |
| OB-02 Alta | extra perdido, T01 | formatter+allowlist explícitos | A01 e caplog legado | Resolvido; extra arbitrário continua proibido |
| OB-03 Alta | falha IA só Chat, T03/T09 | turno comum três canais | G04 parametrizado/MU-07 | Resolvido; sem conteúdo |
| OB-04 Alta | HTTP↛worker, T02/T04 | header causal/sinais/reset | B06–08/X-01 | Resolvido com Redis/processos separados |
| OB-05 Alta | embedding sem causa, T06 | provider.call categoria+stack segura | F06/X-01 | Resolvido; erro sem resposta pode ter usage unknown |
| OB-06 Alta | usage perdido, T08 | observação real por create | F02–08/K04 | Resolvido; consumo não retornado permanece desconhecido |
| OB-07 Alta | D14 estático, D16 | histórico imutável+novo contrato | J07/gate D | Implementado e commitado em `13816e8`; CI pendente |
| OB-08 Média | ausência Institution, T11 | fontes backend/contexto | H01–06/X-01 | Resolvido nos pontos autorizados; ausência não vira instituição fictícia |
| OB-09 Média | texto em exceções, T11 | sem mensagem/SQL/locals | H07–08/MU-05 | Resolvido na saída configurada; logs externos não atestados |
| OB-10 Média | task SUCCESS/document FAILED, T04/T05 | terminais independentes | E08 | Representável; estado de negócio preservado |
| OB-11 Média | erro sem etapa, T05 | failed_stage/stage_durations | E02–05/X-01 | Resolvido nos estágios instrumentados |
| OB-12 Média | PENDING sem início, T04/T10 | publicação IDs+M11/cobertura | M11/K/I05 | Investigável; ausência observada não prova perda global |
| OB-13 Média | SQL/persistência invisíveis, T09 | retrieval/turn terminais | G05/G06 | Resolvido; sem SQL/conteúdo |
| OB-14 Baixa | publicação duplicada, T01/T04 | helper trata falha antes do robust | D04 | Resolvido sem mudar transação |
| OB-15 Baixa | throttle sem scope, T03 | scopes fechados/DRF handler | C05/composite scopes | Resolvido; sem IP/cache key |
| OB-16 Baixa | terceiros verbosos, T01 | níveis+formatter seguro comum | A03/H07/A06 | Resolvido na configuração da aplicação |
| OB-17 Baixa | jobs.md divergente, docs | default production documentado | inspeção config/celery.py | Corrigido documentalmente |
| OB-18 Baixa | content_too_large no summary, fora de escopo aprovado | nenhuma mudança | summary.py preservado | **Diferido: depende de autorização específica**; comportamento fail-safe anterior mantido |


### Retomada: F-01–F-14 e ENV-01

| Finding | Correção/evidência própria | Situação nesta versão |
| --- | --- | --- |
| F-01 | Exclusão exclusivamente de X-Request-ID nos três casos vizinhos; ambos UUID4 canônicos; todos os demais headers iguais | Aprovado pelo responsável; casos LF passaram |
| F-02 | Import absoluto config.settings.observability; test_api_settings verde, incluindo runpy | Corrigido; aprovado manter base.py sob validação |
| F-03 | Estado inicial unknown; sucesso só após conclusão; BaseException observada e relançada, antes/depois de commits reais | Novos casos SystemExit/KeyboardInterrupt passaram |
| F-04 | Terminal preserva erro primário e state_update_failed/tipo secundário seguro se mark_failed falha | Casos permanente/interno passaram |
| F-05 | RedactInvitationURL restaurado nos três loggers; argumento malformado redigido sem quebrar request | Filtros e handler adicional verificados |
| F-06 | Raiz real de fontes, sem depender de /backend/; deque guarda os 24 frames mais internos | Pilha profunda em caminho de implantação simulado passou |
| F-07 | IntegrityError→database_error; conexão DB→database_unavailable; Redis específico→cache; ConnectionError/TimeoutError→network; OSError genérico sem adivinhar storage | Novos testes afirmam códigos, com redis.exceptions; Redis indisponível real também coberto |
| F-08 | Mixins observam negação real uma vez; scopes Chat/Widget/Integração/DRF; login browser/admin anotam escopo antes do 429 | Regressões de quota/contabilidade e casos HTTP passaram |
| F-09 | embedding identifica etapa; mixed invalid score mantém answered com anomaly_code; inativo é conflict/INFO | Casos reais de turno/persistência passaram |
| F-10 | Entrada/bind/reset fail-open; flag de contexto inválido oculta tenant antigo; exceção de domínio não é absorvida | Falhas injetadas e isolamento passaram |
| F-11 | Duplicata celery.app.trace filtrada; task_revoked; limites derivados de task/RETRY_POLICY; sinais parentais isolados | X-01 novo tem um ERROR Celery; revogação/isolamento passaram; SIGKILL real continua não verificado |
| F-12 | /painel/ vincula instituição após autorização; níveis customizados normalizados; funções _obsolete e chamadas vazias removidas | Casos focados passaram |
| F-13 | Sete testes específicos de fila/Widget/credencial/limite/storage/header/search e relógio controlado 3 ms/7 ms | 14/14 mutações detectadas, com baseline verde e restauração exata |
| F-14 | Evidências por rodada; tabela de overhead substituída; conclusões específicas separadas da global | Diretórios por rodada e relatório corrigidos. Higiene e limpeza executadas no encerramento documental (DOC-01/DOC-02, §29); originais locais com hashes. Aguarda conferência final |
| ENV-01 | Cópia LF da mesma base + overlay, core.autocrlf=false local; original sem conversão de política | Gates LF passaram; **global LF final: 5039 passed, 1 failed, 66 skipped, 4 deselected**, exit 1; a única falha é a restauração fixa, que falha também na baseline (§26) |

O checkpoint recebido relatou 16 mutações (9 detectadas/7 sobreviventes) e global LF 4975 passed/6 failed. São evidências atribuídas à revisão independente fornecida pelo usuário; não são contadas como execução própria da retomada.

## 23. Testes por fase

Ambiente: CPython 3.13.15 Windows, Django 6.1.2, Celery 5.6.3, openai 3.39.0 e demais pins existentes. PostgreSQL 18/pgvector e Redis 7.4.11 dedicados, portas loopback 55482/55481. SDK/provider fake, OpenAI real bloqueado pelas fixtures. Credenciais descartáveis ficam fora do repositório.

O interpretador final usa cópia privada dos pacotes existentes fora do OneDrive, sem instalação ou mudança de versões ([comparação](bk-022-evidence/environment-copy.json)). As rodadas iniciais executaram o worktree autorizado; a retomada executou cópia LF da mesma base com overlay autorizado e equivalência de fontes verificada. Não há alteração do venv histórico.

| Execução final da etapa | Passed | Failed | Skipped/deselected | Tempo | Artefato |
| --- | --- | --- | --- | --- | --- |
| A worker separado | 14 | 0 | 0 | 16,43 s | phase-a-cross-process.txt |
| B corrigida | 53 | 0 | 0 | 27,69 s | phase-b-corrected.txt |
| C regressão corrigida | 778 | 0 | 0 | 75,63 s | phase-c-regression-corrected.txt |
| C gate focado | 451 | 0 | 0 | 449,41 s | phase-c-focused-gate.txt |
| D consolidação | 373 | 0 | 0 | 165,31 s | phase-d-consolidation.txt |
| D gate histórico, -m vazio | 292 | 0 | 0 | 152,24 s | phase-d-gate.txt |
| Retomada regressão LF | 507 | 0 | 0 | 230,96 s | remediation-01/regression-lf.txt |
| Retomada estabilizada | 97 | 0 | 0 | 42,44 s | remediation-01/stabilized.txt |
| Retomada pré-contrato | 72 | 0 | 0 | 21,81 s | remediation-01/pre-contract.txt |
| Retomada gate final + X01/contratos | 351 | 0 | 0 | 89,91 s | remediation-01/gate.txt |
| PostgreSQL histórico | 65 | 0 | 0 | 482,40 s | specialized-postgres.txt |
| PostgreSQL retomada | 65 | 0 | 0 | 305,78 s | remediation-01/specialized-postgres.txt |
| Integrações retomada | 4 | 0 | 5106 deselected | 107,96 s | remediation-01/integrations.txt |
| JavaScript histórico | 224 | 0 | 0 | 2,036 s | javascript.txt |
| JavaScript retomada | 224 | 0 | 0 | 1,244 s | remediation-01/javascript.txt |
| Global LF da retomada | 5039 | 1 ambiental | 66 skipped/4 deselected | 5649,59 s | remediation-01/global/pytest.txt |

Rodadas focadas iniciais da retomada também foram preservadas: 1 failed/42 passed/8 errors (proxy current_task sem objeto e colisão de fixtures); 5 failed/55 passed (fixtures a.member e atributo rate inexistentes). O acesso ao proxy foi corrigido e as fixtures ajustadas sem reduzir as garantias observadas; a rodada seguinte teve 60 passed em 12,53 s. Esses erros não foram contados como mutações detectadas.

Os conjuntos se sobrepõem; não somar essas contagens como testes únicos. Logs anteriores com falhas/skips/interrupção permanecem no diretório, com contexto nas seções 6–9.

Reprodução com ambiente descartável autorizado, a partir da raiz: `python -m pytest -m '' backend/tests/test_observability*.py backend/tests/test_bk021_capture_contract.py backend/tests/test_bk022_capture_contract.py backend/tests/test_evaluation_phase_ef06_sut.py --reuse-db --create-db -q -ra`. O glob deve ser expandido pelo shell, como nos comandos originais. Para global: `python -m pytest --reuse-db --create-db -q --tb=short -ra --durations=20`. Configurar DJANGO_SETTINGS_MODULE=config.settings.test, DB_* de teste, CLARUS_INTEGRATION_BROKER_URL e CLARUS_SECURITY_TEST_CACHE_URL. Os três módulos `test_evaluation_phase_c*_postgres.py` exigem namespace `clarus_eval_*` e marker de cluster explicitamente descartável; não remover as guardas para reproduzir.

## 24. Adversariais A–K

| Matriz | Execução/asserção | Resultado/limite |
| --- | --- | --- |
| A01–04 | final JSON, allowlist, CRLF, objetos, terceiros | Passou foundation; conteúdo não serializado |
| A05 | 500 DEBUG=False e subprocess production | Passou; terminal único ERROR/stack segura |
| A06 | memory worker e Redis subprocess stderr | Passou; JSON, sem root hijack/stdout redirect |
| B01–05 | UUID, header válido/inválido, lazy user, barreira/reset | Passou; MU01/MU02 detectadas |
| B06–09 | HTTP/publicação/retry/cadeia em Redis real | Passou; X-01 sem eager |
| B10–12 | origem task/headers ausentes-invalidos/comando | Passou; sem instituição do broker |
| C01–05 | statuses/classificação/scopes simples e compostos | Passou; 4xx não promovido a incidente |
| C06–08 | storage, banco/SQL seguro, Redis indisponível | Passou; regressão de upload e dependências |
| D01t–04t | sucesso, retry, esgotamento, publicação | Passou; X-01 e helper sem duplicata |
| D05t | tarefas/contexto de A/B no mesmo worker | Passou isolamento/reutilização; worker solo processa tasks serialmente |
| D06t | receiver de falha no pai/reconstrução por task | Passou simulação; kill Linux/prefork real **não verificado por ambiente** |
| E01–08 | pipeline real, extração, limites, embed/index_write, reprocesso, obsoleto, permanente | Passou especializados/regressão documental/X-01 |
| F01–08 | sucesso, status de usage, oito categorias, incomplete, batches/retry | Passou; somente fake provider |
| G01–06 | answered/fallback/embedding/SQL/generation/persistence nos três canais | Passou parametrizado e regressão existente |
| G07 | relógio controlado/durações de estágio | Passou; não mede navegador nem soma tempos aninhados |
| H01–06 | fontes backend, payload forjado, concorrência A/B | Passou; MU06 detectada |
| H07–10 | marcadores em linha final, SQL/path/headers, sem endpoint, Widget401 | Passou; proxies/collectors externos não verificados |
| I01–02 | emitter/handler/formatter/metadata e degradação falhando | Passou fail-open sem recursão |
| I03 | sink lento/benchmark | Medido; bloqueio síncrono permanece residual |
| I04–05 | duplicação/conflito, truncamento e lacunas | Passou; cobertura não promete completude |
| J01–05 | autenticação/RBAC/isolamento/upload/canais/Analytics | Regressões específicas e global LF passaram nesses grupos; restauração F07 ambiental separada |
| J06 | AccountedClient/seams/stdout/BK020/scorer | Gate C e bateria completa EF02–EF06 da global passaram |
| J07 | histórico separado, missing/change/digest/closure | Passou guardas positivas/negativas |
| K01–04 | agregados exatos/retry≠falha/labels/unknown≠zero | Passou métricas; M11 SELECT-only |

Não se atribui execução de SIGKILL/prefork, infraestrutura produtiva ou respostas OpenAI reais a esses resultados.

## 25. Mutações

Rodada histórica original: 7/7 detectadas, preservada em mutations.json. O checkpoint recebido relatou 16 independentes: 9 detectadas e 7 sobreviventes; essa evidência é atribuída à revisão fornecida pelo responsável.

A retomada executou **14 mutações reais: 14 detectadas, zero sobreviventes, zero não executadas**. A seleção contém as sete originais e as sete sobreviventes. Uma baseline dos próprios testes passou antes. Cada mutação alterou uma fonte real da cópia LF equivalente, exigiu falha específica e rejeitou erro de fixture/collection como prova. Os bytes e SHA-256 foram restaurados exatamente após cada caso; o worktree autorizado não foi modificado pelo mutador.

[Método, hashes e resultados](bk-022-evidence/remediation-01/mutations/mutations.json); [runner](bk-022-evidence/remediation-01/mutations-runner.txt). MU-11 é a mutação equivalente do limite após extração para política: aumenta o limite no helper em vez de procurar o literal 4 removido. Não houve bypass de fingerprints, atualização de guardas para admitir mutantes ou mudança do protocolo H4.

| ID | Fonte | Teste específico | Detectada | Restauro exato |
| --- | --- | --- | --- | --- |
| MU-01 | config/observability/middleware.py | test_B05_reset_after_exception | Sim | Sim |
| MU-02 | config/observability/middleware.py | test_B02_valid_client_uuid_never_adopted | Sim | Sim |
| MU-03 | config/observability/providers.py | test_F01_F05_F07_usage[unknown] | Sim | Sim |
| MU-04 | apps/documents/rag.py | test_G01_G06_H01_H05_all_channels[no_candidates-chat] | Sim | Sim |
| MU-05 | config/observability/events.py | test_H07_foreign_exception_sanitized | Sim | Sim |
| MU-06 | apps/accounts/permissions.py | test_H01_admin_backend_institution | Sim | Sim |
| MU-07 | apps/conversations/turns.py | test_G01_G06_H01_H05_all_channels[embedding-widget] | Sim | Sim |
| MU-08 | config/observability/celery_signals.py | test_F13_queue_delay_is_not_reported_for_retry | Sim | Sim |
| MU-09 | apps/widget/authentication.py | test_F13_widget_auth_context_before_turn | Sim | Sim |
| MU-10 | apps/integrations/authentication.py | test_F13_integration_credential_context_before_turn | Sim | Sim |
| MU-11 | config/observability/operations.py | test_F13_processing_retry_limit_is_policy | Sim | Sim |
| MU-12 | apps/documents/views.py | test_F13_storage_upload_failure_is_observed | Sim | Sim |
| MU-13 | config/observability/celery_signals.py | test_F13_institution_never_in_publication_headers | Sim | Sim |
| MU-14 | apps/documents/indexing.py | test_F13_retrieval_search_duration_actual_query | Sim | Sim |

## 26. Regressão global

**Global LF da retomada: 5039 passed, 1 failed, 66 skipped, 4 deselected, zero errors**, em 5649,59 s (1h34m09s; runner 5653,69 s). Exit code **1**, não é uma suíte inteiramente verde. [Saída completa](bk-022-evidence/remediation-01/global/pytest.txt), [resultado/inventário final](bk-022-evidence/remediation-01/global/result.json), [inventário inicial](bk-022-evidence/remediation-01/global/preflight.json).

A única falha é `test_C01_real_pg_dump_restore_keeps_authority_current`, que chama o contêiner fixo `clarus-bk012-postgres`, confirmado exited. O controle próprio de baseline LF reproduziu a mesma falha, com os outros 13 casos aprovados. Nenhum relaxamento, substituição silenciosa ou inicialização desse contêiner foi feito. As **cinco regressões BK-022 do checkpoint estão corrigidas e passaram na global**.

Dos 66 skips, 65 exigem perfil PostgreSQL `test_clarus_eval_*`/cluster descartável provisionado e passaram na execução especializada posterior; um depende de criação de symlink, não permitida pelo host Windows. Quatro testes integration foram deselected pelo perfil padrão e passaram na rodada própria com Redis. Os resultados dessas rodadas estão registrados separadamente, sem reclassificar os skips da global como passed.

As **521 fontes/fixtures permaneceram byte a byte inalteradas na cópia LF durante a global**. A cópia usa a mesma base aprovada e overlay autorizado, com core.autocrlf=false local. O worktree original não foi convertido e não há .gitattributes nem alteração global de Git. A equivalência do código canônico com o worktree é verificada na auditoria final.

A global anterior permanece preservada em global.txt/global-result.json: 4402 passed, 353 failed, 226 errors, 66 skipped, 4 deselected; exit1, 6206,33 s (runner 6210,897 s), fontes inalteradas. O digest do mapa Unicode sobre bytes CRLF falhava também na baseline. Essa rodada não é um gate verde e não foi apagada pela nova execução. O checkpoint recebido relatou global LF 4975 passed/6 failed: cinco regressões e uma falha ambiental; esses números são atribuídos à revisão independente fornecida pelo responsável.

A global inteira incluiu EF02–EF06 e seus mutacionais históricos. A fixture EF04 recalculou nove modos incluindo dev36; inspeção de subprocessos/atividade confirmou o trabalho e nenhum processo global foi interrompido. Não há evidência de CI ou produção implícita nesses resultados locais.

## 27. D-16 e auditoria histórica

[Baseline imutável](bk-022-evidence/historical-baseline.json): 43 arquivos BK-021, manifesto SHA-256 `0617a5177431b13f0891c05b36276b6eda9b05d199928fdac7569b022408d1fb`. A guarda antiga verifica bytes do objeto Git b913b03; não foi editada para acomodar instrumentação. Os seis arquivos históricos instrumentados estão listados em [d16-source-differences.json](bk-022-evidence/d16-source-differences.json).

Novo `clarus.capture-source/bk-022/1`: inventário de **123 fontes**, estático e separado do working tree, sem admissão de producer/runtime fingerprint. Fechamento AST de imports locais e raízes dinâmicas explícitas inclui middleware/sinais/auth/canais/comando de métricas. Candidato atualizado uma vez após congelar as correções da retomada: SHA-256 `9e688e7116c3348fc79ce380069017e0c133b2ad6a6d0b3dd5c7a31c921bb4b6`. Verificador stdlib e gate 351 passaram em fontes reais. Guardas verificam ausência, alteração, digest, versão e fechamento, sem monkeypatch externo para contornar identidade. CRLF é normalizado para LF conforme contrato existente.

| # | Auditoria | Resultado/evidência |
| --- | --- | --- |
| 1 | D14 BK021 | Guarda/manifesto histórico preservado; execução contra b913 |
| 2 | Hashes anteriores | Inalterados; comparação canônica LF/Git e guardas imutáveis |
| 3 | b913 disponível | Objeto commit verificado, ancestral de HEAD; árvores aprovadas iguais |
| 4 | bk022 separado | Versão própria, 123 fontes, sem producer admission |
| 5 | Fechamento | AST/imports e raízes runtime; testes negativos de dependência/ausência |
| 6 | Bypass por monkeypatch | Nenhum; mutações restauradas e guardas não alteradas para admissão |
| 7 | PRODUCERS | Registro e fontes byte-canônicos iguais ao objeto aprovado |
| 8 | Scorer H4 | Protocol/process preservados; EF02–EF06 e mutacionais históricos passaram |
| 9 | Métricas BK020 | Sem alteração semântica; goldens/reprodução/invariância passaram |
| 10 | stdout legado | F07/avaliação preservados; novos logs somente stderr |
| 11 | caplog | Atributos necessários e contagem sem redundância preservados na global |
| 12 | Auth/RBAC | Sem relaxation; regressões de autorização e isolamento passaram |
| 13 | Cota BK021 | Política e admissão preservadas, somente scopes observados |
| 14 | Estados Document | Sem estado novo/alteração para facilitar logging; interrupções conservam persistido |
| 15 | Migrações | Nenhuma nova; makemigrations --check --dry-run: No changes detected |
| 16 | Contratos públicos | UUID header aditivo aprovado; body/status/assinaturas preservados |

Workflow `.github/workflows/bk022-contracts.yml` prepara full fetch, ancestralidade b913 e `python -m tests.verify_bk022_sources` com biblioteca padrão. **CI não executada.** Verificação local de Git/contratos não atesta execução remota. O contrato e as fontes foram commitados pela revisão independente (§33), que o verificou em clone limpo dos commits; o contrato só fecha no quarto commit, portanto seus testes não passam nos três primeiros isoladamente. No encerramento documental o verificador stdlib foi reexecutado no worktree com o mesmo digest. Não se altera PRODUCERS nem se alega producer BK-022 admitido.

## 28. Overhead

Medição imutável da retomada: [gate/overhead.json](bk-022-evidence/remediation-01/gate/overhead.json), benchmark do gate de 351 testes, com processo aquecido, perf_counter_ns, provider fake e persistência RAG real.

| Operação | Amostras | Mediana ms | p95 ms |
| --- | --- | --- | --- |
| HTTP sem middleware | 500 | 0.0042 | 0.0072 |
| HTTP com observabilidade | 500 | 0.13185 | 0.2151 |
| Formatter | 1000 | 0.0163 | 0.0288 |
| Emissão → StringIO | 1000 | 0.0692 | 0.1071 |
| RAG logger desabilitado, metadata ativa | 20 | 15.492 | 18.2879 |
| RAG JSON → StringIO | 20 | 13.56075 | 17.4053 |
| Sink lento, sleep solicitado 1 ms | 10 | 1.74475 | 1.843 |

1520 linhas/428366 bytes formatados. Os modos foram executados sequencialmente: variância de DB/OS/cache pode produzir p95 ou mediana menores com logging. Isso não demonstra ganho de desempenho. O modo desabilitado ainda constrói metadata. StringIO não representa disco/IPC/coletor; escrita síncrona bloqueada não tem limite superior demonstrado. Nenhum threshold, SLO ou overhead produtivo foi aprovado.

F-14: o antigo overhead.json foi sobrescrito pela global anterior. A tabela antiga foi retirada, sem reconstruir um arquivo fictício. Rodadas de retomada usam diretórios distintos (regression-runtime, gate, global e integrações) e não sobrescrevem a medição referenciada acima. A global produz uma medição adicional separada.

## 29. Infraestrutura

Coleta/forwarding de stderr, WSGI/worker/proxy/CDN, armazenamento, rotação, retenção, perda, backup, ACL, consulta, NTP, filas/heartbeats, alertas e SLOs não estão comprovados em produção. Containers pertencentes à execução estão identificados em [services.json](bk-022-evidence/services.json). Não foram usados serviços institucionais nem OpenAI real. A limpeza removeu somente os containers de teste com ownership confirmado; o [registro final](bk-022-evidence/remediation-01/cleanup.json) documenta IDs e remoção do segredo descartável, sem tocar o contêiner legado parado.

**Higiene (DOC-01).** `clarus-bk022-hygiene.py`, executado sem modificação no encerramento documental, higienizou seis artefatos e **terminou com exit 1**: ignora arquivos que não são UTF-8 e sua própria verificação final acusou os três restantes ([artifact-hygiene.json](bk-022-evidence/remediation-01/artifact-hygiene.json), que os mantém em `remaining_personal_paths`). Um complemento separado, com as mesmas regras e preservação de bytes, tratou somente `global.txt`, `mutation-MU-05.txt` e `phase-c-regression.txt` ([artifact-hygiene-complement.json](bk-022-evidence/remediation-01/artifact-hygiene-complement.json)). Total: nove artefatos, nove originais arquivados com SHA-256; `phase-c-regression.txt` e `remediation-01/overlay-update.txt` foram resumidos. O complemento abortou duas vezes por erro de sintaxe, antes de ler ou gravar qualquer artefato, e terminou com exit 0 na terceira tentativa. Verificação final, com o segredo ainda disponível: zero caminhos pessoais nas evidências e nos documentos BK-022 e zero ocorrências exatas do segredo em docs, backend, .github e README. Textos gravados depois da remoção do segredo (registros da limpeza e edições documentais) foram verificados somente por padrões, pois o valor exato já não existia para comparação. Os originais estão em `%TEMP%`, que **não é armazenamento durável**.

**Limpeza (DOC-02).** Executada depois da higiene. A revisão pedia limpar somente com a higiene verde: o script original havia terminado com exit 1, e a limpeza prosseguiu com base no complemento (exit 0) e na varredura limpa, feita com o segredo ainda presente. IDs, rótulo, `--rm` e ausência de sessões PostgreSQL foram consultados manualmente antes da execução; o script valida por si somente ID e nome. `clarus-bk022-cleanup.py` precisou de três execuções: as duas primeiras pararam um container cada e terminaram com **exit 1** no assert imediato de ausência, pois a remoção `--rm` é assíncrona; a terceira (exit 0) encontrou ambos ausentes, removeu o segredo e gravou o registro. Por isso `cleanup.json` mostra `already_absent`, embora as duas remoções tenham sido desta limpeza. Rastro e comparação antes/depois: [cleanup-trace.json](bk-022-evidence/remediation-01/cleanup-trace.json).

## 30. Limitações

Eventos podem se perder em SIGKILL/destino indisponível; ausência não demonstra sucesso nem consumo zero. Logging síncrono pode bloquear em pipe lento. Captura/publicação não transacionais, sem outbox. Timeout pode consumir tokens desconhecidos. Queue delay sofre clock skew; NTP é externo. Redelivery/eventos sem ID estável podem limitar deduplicação. Métricas são apenas o observado em uma janela finita.

Instituição/timestamp/canal podem reidentificar alguém em instituição pequena; acesso/retenção dependem da operação. Logs exatos não substituem Analytics. Abstenção textual do modelo não é detectada automaticamente. Worker real foi solo no Windows; morte Linux/prefork não atestada. Limitações documentadas BK-021 permanecem. O contrato commitado não substitui CI nem aprovação produtiva.

## 31. Arquivos

- A: novos `backend/config/observability/{events,formatting,middleware,celery_signals,apps,__init__}.py`, `backend/config/settings/observability.py`; ligação em base.py; testes foundation/worker.
- B: helpers observability/{jobs,exceptions,throttling}.py; config/throttling.py; documentos views/signals/publicadores; testes errors.
- C: observability/{operations,providers,turns}.py; processing/indexing/embeddings/rag, generation, conversations/turns/views, index_documents; auth/permissões em accounts/widget/integrations; testes ai/documents; contratos/testes BK-022 e adaptação de verificação histórica BK-021/EF06.
- D: observability/{metrics,query}.py; operational_backlog.py; comando operational_metrics; testes metrics/operational_proof/X01 e worker fake; verify_bk022_sources.py e workflow CI.
- Documentação: este relatório, runbook, architecture/jobs.md, security.md, README e evidências novas. Manifesto BK-021/PRODUCERS/scorer/summary não modificados.

O [inventário Git anterior aos commits](bk-022-evidence/remediation-01/git-final.json) contém os caminhos modificados e criados/untracked naquele momento, incluindo fontes, testes, workflow e evidências. Fontes, testes e workflow estão hoje nos commits da §33. A retomada acrescenta failures.py, testes checkpoint e instrumentação dos escopos/admin/painel; mantém a separação de fontes históricas.

## 32. Critérios AC-01–AC-20

Classificação de aceite **técnico local**; limitações externas não se convertem em comprovação produtiva.

| AC | Classificação | Evidência e limite |
| --- | --- | --- |
| 01 | Atendido | Schema/allowlist; gate351; 50/50 X01 linhas válidas |
| 02 | Atendido | UUID4 servidor/headers; três mundos vizinhos; MU02 |
| 03 | Atendido | Upload→Redis→worker separado→indexação, sem eager |
| 04 | Atendido | Subprocess production DEBUG=False, um terminal seguro |
| 05 | Atendido | Retry/sucesso/falha/revogação separados; E08/X01 |
| 06 | Atendido | E02–05 e X01 embed, estados de negócio preservados |
| 07 | Atendido | Oito categorias F06, sem conteúdo na linha final |
| 08 | Atendido | G07 e clocks3/7ms; durações locais/fila separadas |
| 09 | Atendido | Usage real SDK; MU03; X01 4reported/4unknown |
| 10 | Atendido | Três canais; F09/MU04/MU07; global |
| 11 | Atendido | M01–11, JSONL/command e SELECT-only |
| 12 | Atendido | Fontes backend; MU06/MU09/MU10 |
| 13 | Atendido | Barreira A/B, X01 concorrente, H09 sem rota |
| 14 | Atendido | Marcadores no JSON final, MU05, auditoria X01 |
| 15 | Atendido | Reconstrução somente pelo X-Request-ID |
| 16 | Atendido | K03; rejeição de labels institucionais/IDs |
| 17 | Atendido | Emitter/handler/context fail-open; erro primário preservado |
| 18 | Atendido quanto à execução e regressões pertinentes | Global5039; especializados/contratos verdes; restauração F07 falha também na baseline e symlink permanece não verificado por ambiente |
| 19 | Atendido | Requisitos/models/migrations inalterados; makemigrations No changes |
| 20 | Atendido | Runbook; 14/14 mutações detectadas, incluindo sete obrigatórias |

Verificações adicionais bloqueadas por ambiente: restauração pelo contêiner fixo parado e criação de symlink no host. Prefork/SIGKILL, CI e infraestrutura produtiva: não executados/não verificados. Não são declarados aprovados por esses critérios locais.

## 33. Git Final

**Estado atual.** Branch `feat/bk-022-observability`, HEAD `13816e8`, quatro commits locais sobre `83da0fc`, criados pela revisão independente com autoria do usuário e sem coautoria de IA:

| Commit | Mensagem | Arquivos |
| --- | --- | --- |
| `44c4f5b` | feat(observability): add structured telemetry, correlation and error taxonomy | 25 |
| `dc72fb6` | feat(observability): instrument documents, providers and RAG turns | 12 |
| `463636b` | feat(observability): derive operational metrics from structured events | 4 |
| `13816e8` | test(observability): add regression suites and the BK-022 source contract | 20 |

Fora dos commits, para o quinto commit: README.md, docs/architecture/jobs.md, docs/security.md, este relatório, o runbook e as evidências. Nenhum push, PR ou staging. `git diff 13816e8 -- backend .github` vazio.

**Retrato histórico, anterior aos commits.** `git-final.json` e `git-diff-check.txt` foram gerados com HEAD `83da0fc322807b1604d8a1361a07b60967dbd779`, antes dos quatro commits, e descrevem aquele momento: nenhum commit novo e nenhuma alteração staged. Nenhum push, merge, rebase, amend, reset, clean, stash, prune, gc ou PR nesta execução. Nenhuma identidade/coautoria de IA introduzida.

[Auditoria Git e arquivos exatos, anterior aos commits](bk-022-evidence/remediation-01/git-final.json), [diff check](bk-022-evidence/remediation-01/git-diff-check.txt). As refs main/origin/main são locais; atualização remota não foi comprovada. b913 é objeto verificável/ancestral e as árvores aprovadas correspondem. Guardas/manifestos históricos, PRODUCERS e scorer são canonicamente iguais aos objetos aprovados; o candidato BK-022 é separado.

A cópia LF é artefato descartável de testes da mesma base + overlay, sem converter outra worktree nem criar base alternativa. A comparação entre código autorizado e cópia executada detectou somente diferenças de finais de linha, sem diferença adicional. A revisão independente organizou os quatro commits com a identidade configurada do usuário.

## 34. Status

**BK-022 IMPLEMENTATION COMPLETE — INDEPENDENT REVIEW: APPROVED WITH DOCUMENTED LIMITATIONS**

Documentação pronta para conferência final e quinto commit; CI não executada; produção não autorizada.

Conclusão de implementação técnica A–D/T01–T11, com evidências locais, correções do checkpoint, X-01, 14 mutações e contratos verificáveis no commit `13816e8`. A global foi executada integralmente: a falha ambiental F07 e o skip de symlink estão documentados, sem serem tratados como testes aprovados.

Não é autorização de deploy, aprovação de CI ou comprovação de operação produtiva. Coleta/armazenamento/retenção/acesso/NTP/alertas e overhead definitivo permanecem decisões operacionais. Continuam necessários a conferência final da documentação, o quinto commit e a execução da CI.

