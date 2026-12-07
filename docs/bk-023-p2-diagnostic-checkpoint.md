# BK-023 P2 — Checkpoint técnico SY-01 / SY-07

Data da execução: 2026-12-02. Somente diagnóstico autorizado por D-08.
Baseline: `12a6e3e2b9f8761050918aa1cddc22e2a9bfa04e`.
Resultados observados nesta rodada; não são aprovação técnica independente.
Evidência sanitizada: [diagnostic-snapshots.json](bk-023-evidence/p2/diagnostic-snapshots.json).
Logs completos ficam em `bk-023-evidence/local-only/`, ignorados pelo Git.

Repetição final registrada em [diagnostic-snapshots-final.json](bk-023-evidence/p2/diagnostic-snapshots-final.json). S-21 foi revalidado com Token real, PID de readiness e 14 bytes de protocolo recebidos sem resposta. [retry-transport.json](bk-023-evidence/p2/retry-transport.json) preserva a identidade lógica e a sequência real de S-44, incluindo before/after publish, erros do socket e postrun.

## SY-01 — CONFIRMED, com observação temporal finita

1. **Hipótese:** publicação Redis pode aguardar resposta indefinidamente quando o endpoint aceita TCP e permanece silencioso. Inspeção sugere ausência de timeout de leitura; uma execução finita não prova duração infinita.
2. **Método:** listener exclusivo em loopback aceita conexão sem responder. Outro processo executa POST multipart pela pilha real Django/DRF e publica via Celery/Kombu. O supervisor espera o processo pelo sistema operacional, com watchdog independente de 8 segundos após o aceite.
3. **Ambiente:** Windows; Celery 5.6.3, Kombu 5.6.2, redis-py 6.4.0; PostgreSQL/pgvector e Redis descartáveis verificados pelo preflight P1. Sem worker consumidor. `broker_transport_options={}`; nenhum timeout foi acrescentado.
4. **Resultado:** TCP aceito; documento e blob commitados, status PENDING, attempt 0, zero chunks. Sem resposta HTTP até o watchdog; processo próprio encerrado. Na rodada completa: 8,023 s após o aceite. O limite é segurança do experimento, não SLA do produto.
5. **Eventos:** nenhum `task.publish_failed` durante a janela bloqueada. Falta também confirmação de publicação e de conclusão HTTP. Readiness do filho e conexão aceita distinguem bloqueio de falha de bootstrap/fixture.
6. **Bloqueio:** reproduzido durante toda a janela finita. Classificação CONFIRMED refere-se ao bloqueio reproduzido com a configuração sem limite efetivo observado; não afirma que se esperou infinitamente.
7. **Impacto:** persistência sobrevive, mas a requisição não devolve o resultado best-effort durante a observação. A falta de timeout limita a capacidade de encerrar a tentativa quando o transporte não responde.
8. **Contrato afetado:** disponibilidade da publicação best-effort e diagnóstico de documento persistido sem entrega. Recuperação possível pelo mecanismo existente `/process/`, exercitado em S-22 após conexão recusada; a recuperação do mesmo documento silencioso não foi apresentada como teste executado.
9. **Alternativas para decisão separada:** limites de conexão/leitura do transporte; execução de publicação com limite próprio; desenho durável de publicação. Nenhuma alternativa foi implementada. Limites podem gerar publicação de resultado desconhecido e duplicação; desenho durável amplia produto/contrato.
10. **Risco e decisão:** severidade **alta para disponibilidade**, justificada por chamada síncrona sem término observado; prevalência e impacto em carga não medidos. Coordenação deve decidir se altera contrato/timeouts/arquitetura e qual aceite temporal adotar. Nenhuma decisão pendente foi presumida aprovada.

## SY-07 — CONFIRMED

1. **Hipótese:** falha ao republicar retry pode divergir do estado documental e dos eventos de recuperação.
2. **Condição:** primeira indexação real alcança o SDK fake, que sinaliza uma barreira antes de devolver timeout transitório. As tasks, autoretry e backoff existentes executam sem substituição.
3. **Ponto da falha:** o worker lê do Redis real e publica por proxy TCP próprio. Upload e processamento já tiveram publicação bem-sucedida; a primeira publicação de indexação atravessou o mesmo proxy, com bytes encaminhados e `after_task_publish` registrado. O supervisor fecha proxy e conexões antes de liberar o timeout. A republicação aparece com o **mesmo task ID**, headers `retries=1`, `before_task_publish`, `ConnectionRefusedError` no transporte e ausência de `after_task_publish`.
4. **Republicação:** não confirmada; zero mensagens pendentes na fila própria, nenhuma segunda execução. A observação vai até o `task_postrun` real, não apenas até o fake dizer que falhou.
5. **Estado Celery:** `REJECTED`, observado passivamente em `task_postrun`. A implementação instalada de `Task.retry` converte falha de `S.apply_async()` em `Reject(..., requeue=False)`. Não há result backend para uma segunda fonte de estado.
6. **Documento:** READY, texto preservado, attempt de processamento 1, zero chunks antes da recuperação. Somente uma tentativa de indexação executada.
7. **Eventos:** `document.indexing outcome=retry recovery=retry`; não há `task.retry` nem `task.failed` para esse encerramento. O log da biblioteca informa rejeição, mas o evento de negócio sugere recuperação automática sem entrega efetiva.
8. **Recuperação:** worker encerrado, `index_documents --document-id` executado sem mudar domínio; conjunto completo de chunks recuperado. Pergunta posterior respondeu com fontes do pipeline.
9. **Impacto:** documento pesquisável somente após recuperação operacional observada. Severidade **alta para recuperação/operabilidade**: a indicação de retry automático não corresponde a uma mensagem entregue. Não se afirma perda universal em toda configuração ou após qualquer falha de rede.
10. **Decisão necessária:** tratamento da falha de republicação, semântica dos eventos e procedimento de recuperação devem retornar à coordenação. Opções incluem tornar rejeição explícita na observabilidade, rever política de publicação/acknowledgment ou avaliar publicação durável. Todas exigem decisão própria; nenhuma correção ou compensação nova foi feita.

## Limites e separação de vereditos

Os dois experimentos cumpriram o propósito diagnóstico. Os comportamentos observados continuam findings de produto abertos; testes diagnósticos verdes não os aprovam.

S-43 permanece **NOT EXECUTED — ENVIRONMENTAL LIMITATION**. WSL Ubuntu-24.04 está disponível, mas o intérprete Linux configurado não tem Celery, Kombu, Redis, psycopg, Django, OpenAI, pytest ou pgvector. Não houve prefork, morte de executor ou redelivery observado. O pool solo não substitui essa prova. D-14 continua pendente.

O contrato local de jobs já documenta o acknowledgment em perda de filho como dependente da configuração. A [documentação oficial do Celery 5.6](https://docs.celeryq.dev/en/v5.6.3/userguide/tasks.html) também distingue late ack de rejeição por perda de worker. Essa referência é contexto documental, não resultado de S-43.
