# BK-022 — Runbook de observabilidade operacional

Este procedimento é para operadores autorizados da plataforma. Não cria acesso para administradores institucionais e não substitui os contratos de divulgação do Analytics/BK-019. A aplicação não oferece endpoint para consultar eventos. Controle de acesso, coleta, armazenamento, rotação e retenção produtivos ainda precisam de decisão e comprovação operacional; **30 dias não é uma política aprovada**.

## Emissão e processos

Todos os eventos usam `clarus.events/1`, uma linha JSON em stderr. stdout continua reservado aos contratos dos comandos F07, avaliação e comandos existentes. O worker deve carregar as configurações normais do Django; o default real de `config/celery.py` é **production**. Desenvolvimento deve selecionar explicitamente `config.settings.development`.

```sh
# Exemplo de processo Linux; pressupõe variáveis de produção já provisionadas.
DJANGO_SETTINGS_MODULE=config.settings.production celery -A config worker -l info
```

`CELERY_WORKER_HIJACK_ROOT_LOGGER=False` e `CELERY_WORKER_REDIRECT_STDOUTS=False` preservam a configuração comum e stdout. O logger de tasks propaga para o handler JSON seguro. Eventos operacionais têm INFO explícito; `CLARUS_LOG_LEVEL` controla o nível raiz dos demais logs. Bibliotecas verbosas ficam em WARNING. Mensagens e args de terceiros são suprimidos; nome de biblioteca, nível e exceção técnica permanecem quando disponíveis.

Sem um coletor de stderr, estes eventos não constituem armazenamento durável. Não presumir configuração de WSGI, proxy, CDN, Kubernetes, Docker produtivo ou agregador externo a partir dos testes locais.

## Começar pelo X-Request-ID

1. Obter somente `X-Request-ID` da resposta, por exemplo pelo painel Network do cliente ou por `response.headers["X-Request-ID"]` em um cliente HTTP autorizado. Não anexar body, cookies, Authorization ou headers completos ao incidente.
2. O valor é UUID4 gerado pelo servidor. Um `X-Request-ID` enviado pelo cliente é ignorado para a identidade interna.
3. Consultar um arquivo JSONL coletado por operação autorizada. Exemplo com `jq`:

```sh
REQUEST_ID='UUID4_OBTIDO_DA_RESPOSTA'
jq -c --arg r "$REQUEST_ID" 'select(.request_id == $r or .correlation_id == $r)' events.jsonl
```

A consulta por igualdade encontra a cadeia normal HTTP → publicação → processamento → indexação → provider. Para incluir uma falha de worker sem contexto causal, usar também o relacionamento por task_id, sem fornecer manualmente esse ID:

```sh
PYTHONPATH=backend python - "$REQUEST_ID" events.jsonl <<'PY'
import json, sys
from config.observability.metrics import read_events
from config.observability.query import reconstruct
with open(sys.argv[2], encoding="utf-8") as source:
    rows, coverage = read_events(source)
for row in reconstruct(rows, sys.argv[1]):
    print(json.dumps(row, ensure_ascii=True))
print(json.dumps({"coverage": coverage}), file=sys.stderr)
PY
```

O helper mantém a ordem do arquivo e fecha a relação causal por request_id, correlation_id e task_id. Não infere um request HTTP para tasks sem origem. Em capturas de vários processos, ordem física das linhas e `ts` não constituem uma ordenação monotônica global.

## Perguntas de triagem

| Pergunta | Evidência |
| --- | --- |
| Qual componente falhou? | component, event, outcome, error_code, exception_type e stack técnica |
| Qual requisição? | request_id e header X-Request-ID |
| Qual instituição? | institution_id quando obtido de fonte autorizada; ausência significa contexto não estabelecido, nunca instituição zero |
| Qual job/tentativa? | task_id, task_name, attempt; processing_generation/processing_attempt são contadores documentais distintos |
| Onde o documento parou? | document.processing/document.indexing, failed_stage e stage_durations_ms |
| Provider ou retrieval? | provider.call com categoria técnica; retrieval.embedding/retrieval.search e rag.turn identificam a fronteira |
| Qual consumo conhecido? | Somente provider.call com usage_status=reported; coverage e chamadas desconhecidas acompanham a soma |
| A telemetria está completa? | Não há garantia: telemetry.degraded, linhas inválidas, duplicatas e lacunas inferíveis ajudam a identificar degradação |

## HTTP

`http.request` é o terminal único. 200/201 são sucesso; 400/404/405 são client_error; 401/403 access_denied; 409 conflict; 429 throttled; 502 dependency_failed; 503 dependency_unavailable; 500 internal_error. 4xx esperados são INFO, 503 é WARNING e 500/502 são ERROR.

500 não tratado usa `got_request_exception` para obter a stack, pois Django pode converter a exceção antes do middleware externo. Não há AdminEmailHandler para enviar conteúdo de request. O registro não inclui path bruto, query string, body, e-mail, IP, credenciais ou mensagem da exceção. `route` é o padrão resolvido, com placeholders.

A duração HTTP termina ao obter a resposta/abrir o stream. Não mede download completo de FileResponse nem latência do navegador. A duração também não inclui toda a escrita do próprio registro; o custo síncrono da emissão é medido separadamente no benchmark.

## Publicação e jobs

| Evento | Interpretação |
| --- | --- |
| task.published | Publicação observada; não demonstra início do worker |
| task.publish_failed | Publicação falhou; estado previamente commitado permanece recuperável pelo fluxo existente |
| task.started | Execução começou, attempt=retries+1 |
| task.retry | Retry observado; não é falha definitiva |
| task.succeeded | Sucesso técnico da task, não necessariamente sucesso documental |
| task.failed | Falha definitiva; worker_lost quando a evidência técnica existe |
| task.revoked | Revogação observada; não implica execução ou sucesso documental |
| task.rejected | Anomalia de reconhecimento/rejeição/processamento da mensagem |

O task_id lógico se mantém em retries, até quatro tentativas totais, com backoff/jitter originais. Redelivery é diferente de retry e pode reutilizar o mesmo task_id/attempt. Não deduzir consumo a partir de contagem de tentativas.

A publicação registra IDs documentais confiáveis mesmo se não houver início posterior. Um erro ao publicar o filho não herda o ID do pai como se fosse o filho: o task_id desconhecido é omitido. Falhas do callback robust não produzem uma segunda falha independente do publicador.

`clarus_correlation_id` é a correlação causal; o correlation_id nativo do Celery continua com sua semântica própria. Institution não é enviada em header. O worker recarrega Document para estabelecer o contexto institucional. Tasks sem header válido recebem UUID novo e origem task.

O atraso de fila é publicação → prerun com relógio de parede, somente quando mensurável. Não inclui retries com ETA/backoff ou redeliveries como se fossem fila inicial. Pode sofrer clock skew entre hosts; valores negativos são omitidos. NTP e acompanhamento de filas/heartbeats são responsabilidades de infraestrutura.

`worker_lost` sem contexto de filho deve ser relacionado por task_id ao evento de publicação. O receiver foi testado com evidência disponível no pai; **SIGKILL real em Linux/prefork não foi demonstrado no ambiente Windows/solo**. Morte de processo pode impedir qualquer evento terminal.

## Documentos e recuperação

- Processamento: claim, read, extract, normalize, chunk_check, finalize.
- Indexação: claim, index_chunk, embed, index_write.
- O terminal contém duração total e durações das etapas efetivamente observadas. `failed_stage` aponta a etapa da falha; não há evento por chunk.
- `processing_generation` distingue reprocessamento; `processing_attempt` é o contador de negócio; `attempt` é a tentativa Celery.
- `obsolete` é resultado esperado. Uma falha permanente cuja atualização foi recusada pelo fencing não declara a geração nova como FAILED.
- `recovery=retry` indica o próximo caminho recuperável; confirmar publicação e task.retry para saber se houve agendamento efetivo. Um erro transitório no comando síncrono não é um retry agendado.
- `reprocess` usa o fluxo existente de processamento, `reindex` a indexação existente e `correct_file` exige correção do arquivo pelo procedimento administrativo autorizado. Não há recuperação automática nova.

**READY não significa indexado.** Falha de embeddings esgotada pode deixar READY sem chunks. **Task SUCCESS não significa documento saudável.** Um arquivo permanentemente inválido pode produzir document.processing failure, status FAILED e task.succeeded.

Se state_update_failed=true, a tentativa de marcar a falha documental também falhou: consultar o estado atual e o tipo secundário seguro, preservando a exceção primária para diagnóstico. Não alterar status diretamente para corrigir um incidente. Consultar somente os campos operacionais necessários em sessão backend autorizada, por exemplo:

```python
from apps.documents.models import Document

Document.objects.filter(pk=document_id_observado).values(
    "id", "status", "processing_generation", "processing_attempt", "updated_at"
).get()
```

Não imprimir `processed_text`, nome, descrição, file.name ou storage_key. A ação existente `index_documents --document-id ID` escreve índice e exige os poderes operacionais já aplicáveis; o comando de métricas/backlog é somente leitura.

## RAG nos três canais

O turno comum cobre Chat, Widget e Integração. `rag.turn` é emitido após persistência, ou com a etapa da falha. answered, no_candidates, below_threshold e context_budget se distinguem de retrieval_failed, generation_unavailable, generation_failed e persistence_failed. Score inválido descartado é anomalia em anomaly_code=invalid_score; um turno entregue continua answered. Sem candidato válido, invalid_score permanece diagnóstico WARNING. Assistant inativo é conflict/INFO, e falha de embedding usa failed_stage=embedding. Interrupções produzem unknown/interrupted e propagam, sem inferir conclusão.

`rag.retrieval` mantém contagens e scores técnicos seguros do diagnóstico anterior. Pergunta, resposta, prompt, chunks, fontes com nomes, Conversation ID, User ID e external_user_id não são incluídos. `usage_status=not_called` com `operation=generation` informa que geração não foi chamada; o embedding da pergunta pode ter consumo próprio em provider.call.

## Providers e tokens

Categorias: timeout, connection, rate_limited, auth, rejected, server_error, invalid_response, incomplete; unknown apenas quando não há classificação segura. O provider_request_id é técnico e pode auxiliar suporte ao provider. Não anexar mensagens, request/response bodies ou cabeçalhos do SDK.

| Usage status | Leitura correta |
| --- | --- |
| reported | Counters válidos realmente retornados pelo SDK |
| not_returned | Houve resposta, sem usage |
| invalid | Usage fornecido, mas inválido para o contrato |
| unknown | A chamada pode ter consumido tokens; não há evidência para quantificar |
| not_called | Diagnóstico superior, sem criar provider.call fictício |

Cada chamada efetiva/batch tem call_id próprio. Retry pode pagar de novo lotes anteriores: preservar as observações. Uma resposta incompleta/invalidada pode ter usage reportado e esse consumo continua sendo somado. Nunca preencher consumo ausente com zero, estimar dinheiro ou usar o estimador da avaliação como billing observado.

Cached, cache_write e reasoning são detalhes reportados quando presentes; não são quantidades adicionais a somar indiscriminadamente com total/input/output. Para consumo total observado, selecionar o kind total_tokens. Não somar todas as séries de kinds.

## M-01–M-11

```sh
# Ambiente Django autorizado já configurado. stdout é um JSON; stderr é logging.
python backend/manage.py operational_metrics < events.jsonl > metrics.json
python backend/manage.py operational_metrics --request-id "$REQUEST_ID" < events.jsonl
python backend/manage.py operational_metrics --backlog < events.jsonl
```

| ID | Entrega |
| --- | --- |
| M-01/M-02 | http_requests_total, http_duration |
| M-03/M-04 | task_outcomes_total, task_duration, task_queue_delay |
| M-05 | provider_calls_total, provider_duration |
| M-06 | rag_turns_total, rag_duration |
| M-07 | document_outcomes_total, document_duration |
| M-08 | tokens_reported_total, somente counters reportados |
| M-09 | usage_unknown_calls_total por status não reportado, mais coverage de usage |
| M-10 | throttle_denied_total por scope fechado, sem chave/IP/identidade |
| M-11 | documents_backlog, snapshot SELECT-only do estado atual |

Labels usam conjuntos fechados: método, grupo de rota, classe/outcome, task aprovada, operação, modelo aprovado, canal, etapa, código, tipo de token, scope e estado. **Institution, Assistant, Document, request_id, correlation_id, task_id e call_id nunca são labels.** Padrões de rota são agrupados em categorias fixas, sem valores de path.

Histogramas cumulativos em ms: 1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000, 60000, 120000 e +Inf; count/sum/min/max acompanham cada série. São uma representação determinística, não SLOs. Não somar latências aninhadas de HTTP, turno, provider, documento e task como tempos independentes.

A agregação usa memória apenas no lote finito da invocação: não há registry global, persistência, exporter nem serviço de métricas. Dividir arquivos/janelas grandes conforme capacidade operacional. Não usar stdin infinito como tail -f. Não escrever stderr de volta no arquivo de entrada durante a leitura.

### Duplicação e cobertura

- provider.call usa call_id: uma duplicata é removida, uma chamada nova de retry é mantida, inclusive sob redelivery.
- Demais eventos usam event_id quando presente. O fallback task_id+attempt+event é limitado a registros sem event_id e sem redelivery indicado.
- Duplicatas conflitantes são contadas e tornam a evidência ambígua; não são ocultadas.
- Linhas malformadas/truncadas, schema inválido e labels recusados são contados sem imprimir seu conteúdo.
- Linhas recebidas/válidas referem-se à entrada; events_selected/usable_events explicitam a seleção causal.
- Lacunas inferíveis são publicações sem início, início sem terminal e terminal sem início no lote. Não comprovam perda global. Janela parcial, redelivery sem delivery ID, evento perdido e skew limitam inferências.
- A cobertura de usage é sobre chamadas **observadas**, não sobre chamadas que podem ter desaparecido da coleta. Todas as saídas dizem observed_only e collection_completeness=unknown.

### Backlog somente leitura

M-11 diferencia pending_no_file, pending_with_file, pending_with_file_no_start_observed, processing, processing_potentially_stuck, ready, ready_without_current_chunks e failed. Usa o threshold documental já existente `CLARUS_DOCUMENT_STUCK_MINUTES`, sem criar um SLO novo. Correlaciona evidência de processamento por documento **e geração** no input; um evento de geração antiga não demonstra início da nova.

A consulta abrange os documentos atuais do banco, mesmo se --request-id selecionar as métricas de eventos de um incidente. Não é o histórico do estado nem substitui fila/heartbeat. READY sem chunks atuais pode ser uma indexação ainda pendente; PROCESSING antigo é potencialmente preso, não prova de morte. Se o banco estiver indisponível, a saída informa unavailable; não fabrica gauge zero. Não há alteração de documentos nem reutilização do summary institucional com semântica diferente.

## Degradação e limites de investigação

A emissão é fail-open: formatter/handler/emissor não devem interromper a operação. `telemetry.degraded` é uma tentativa independente de conteúdo constante e seguro quando possível. Não há recursão para o logger defeituoso. Falha ao entrar/resetar contexto oculta dados antigos até uma nova entrada válida, evitando atribuição ao tenant anterior. O filtro RedactInvitationURL permanece nos loggers Django relevantes como defesa em profundidade; níveis numéricos customizados são normalizados para as severidades do contrato. Se stderr estiver indisponível, não há garantia de registrar a própria falha. Escrita síncrona lenta pode aumentar latência ou bloquear; não foi criada fila de logging própria.

Ausência de evento não significa sucesso ou ausência de consumo. Um processo pode morrer antes de emitir, haver truncamento, duplicação, interleaving em um destino compartilhado ou perda no forwarding. Captura e publicação não são transacionais e não existe outbox. A consulta read-only ajuda a detectar estados discrepantes, sem reconstruir eventos que nunca foram coletados.

## Antes de produção

Permanecem pendentes: coleta real e forwarding de stderr; configuração WSGI/worker/proxy/CDN e redação de access logs; armazenamento, rotação, retenção e backup; ACL de plataforma e ferramentas de consulta; NTP; operação de workers, profundidade de filas e heartbeat; alertas, thresholds, SLOs e critério definitivo de overhead. Nenhum desses itens é declarado provisionado pelos testes locais.

Telemetria institucional exata tem risco residual de reidentificação por horário/canal em instituições pequenas. Não expor a administradores institucionais nem alimentar o Analytics público. A política definitiva de acesso/retenção depende das decisões operacionais pendentes.

## Evidências e contratos

O relatório [BK-022](bk-022-implementation-report.md) associa tasks, critérios e findings às execuções. X-01 usa HTTP, Redis, worker separado e providers fake; `x01.jsonl` contém as linhas realmente emitidas, e `x01-result.json` registra a reconstrução iniciada somente pelo header.

BK-020 mantém PRODUCERS e scorer próprios. BK-021 mantém o manifesto de 43 arquivos contra `b913b03`. `clarus.capture-source/bk-022/1` é um inventário estático separado, presente no commit `13816e8`, sem admissão de producer. O workflow de contratos prepara verificação histórica em CI; CI só pode ser declarada quando efetivamente executada. A revisão independente concluiu APPROVED WITH DOCUMENTED LIMITATIONS e o código está em quatro commits locais (`44c4f5b`, `dc72fb6`, `463636b`, `13816e8`). Continuam pendentes o commit da documentação, a execução da CI e a autorização de produção.
