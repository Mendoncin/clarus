# BK-023 P2 — Remediation Report

## 1. Executive Summary

Remediação D-16–D-19 implementada sobre o P2 local, sem reconstruir P1/P2. SY-01 recebeu somente limites de transporte; SY-07/F-03 receberam observabilidade e runbook. A política de entrega permaneceu intacta. S-43A e S-43B foram executados separadamente com Celery prefork real em contêiner Linux descartável. Este relatório registra implementação e execução do Codex; não representa aprovação independente.

**BK-023 P2 REMEDIATION COMPLETE — READY FOR INDEPENDENT FINAL REVIEW**. Os oito gates foram demonstrados. A recomendação é nova revisão independente final do Claude Code.

## 2. Git Baseline

Worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD `12a6e3e2b9f8761050918aa1cddc22e2a9bfa04e`. Ancestralidade dos quatro commits P1 `8b3fc67`, `4e6ca76`, `bb6902e`, `12a6e3e` confirmada. Staging inicialmente vazio.

O P2 já estava local e não commitado: cinco arquivos rastreados modificados, helpers/testes novos e documentação/evidências não rastreadas. O inventário anterior à primeira edição, SHA-256 e estados dos outros worktrees estão em [initial.json](bk-023-evidence/p2-remediation/initial.json). O worktree `Clarus` já continha alterações próprias de avaliação; elas não pertencem a esta entrega. Nenhum reset, checkout, staging, commit, push, branch ou worktree novo foi realizado.

## 3. Approved Decisions

| Decisão | Aplicação |
|---|---|
| D-16 | `base.py`: somente `socket_connect_timeout=4.0` e `socket_timeout=5.0` no transporte Redis |
| D-17 | Campos diagnósticos opcionais, sinais existentes, cobertura de terminais no agregador e runbook |
| D-18 | Dois experimentos prefork independentes, filho versus principal/grupo |
| D-19 | Rede Docker interna própria, serviços tmpfs, código backend read-only, usuário sem privilégios e preflight específico |

D-01/02/03/04/07/08/09/12/15 foram preservadas. D-05/06/10/11/13/14 continuam pendentes; esta remediação não as resolve.

## 4. Original Findings

SY-01 HIGH: broker silencioso bloqueava o publisher. SY-07 MEDIUM: falha de republicação deixava trabalho dependente de recuperação operacional. F-03 MEDIUM: intenção de retry podia parecer confirmação de entrega. F-04 MEDIUM: faltava prova prefork. São findings da revisão diagnóstica independente fornecida pela coordenação; os resultados daquela revisão são históricos, não novas execuções desta rodada.

## 5. Scope

Alterações produtivas restritas a `config/settings/base.py` e quatro módulos de observabilidade. Nenhuma alteração em models, migrations, views, serviços documentais, autenticação, geração, retrieval, retry policy, acknowledgment, requeue, visibility timeout produtivo, fencing ou swap. Sem outbox, recuperação automática, scheduler, CI, navegador, analytics ou P3/P4.

## 6. SY-01 Before

A auditoria independente relatou bloqueios de aproximadamente 58,1 s e 43,1 s em `Celery → Kombu Redis Channel → PING → redis-py read_response()`, com TCP aceito e bytes recebidos. Recusa de conexão concluía em aproximadamente 4,1 s. O diagnóstico anterior permanece preservado nos relatórios e evidências P2 originais. Esses tempos não foram repetidos deliberadamente com configuração vulnerável nesta remediação.

## 7. SY-01 After

S-21 utiliza `config.celery.app`, upload/API, autenticação, PostgreSQL e storage reais, listener loopback silencioso e subprocesso com PID controlado. O listener recebeu 14 bytes de protocolo e não respondeu. O transporte encerrou a operação; HTTP 201, documento PENDING e arquivo preservados, zero chunks e evento `task.publish_failed`. O watchdog de 120 s não encerrou o processo. O teste exige conclusão e exit 0 antes desse limite.

Os tempos medidos e a configuração efetiva estão em [scenarios-native.json](bk-023-evidence/p2-remediation/scenarios-native.json), chave S21. Não são SLA produtivo. S-20 e S-22 demonstram, respectivamente, conexão recusada real e recuperação pelo `/process/` com Redis/worker reais.

## 8. Timeout Configuration

Versões inspecionadas: Celery 5.6.3, Kombu 5.6.2, redis-py 6.4.0. O código instalado `Channel._connparams` encaminha as opções ao pool redis-py. Além da inspeção, uma conexão real do objeto Celery `config` confirmou kwargs 4/5 e `socket.gettimeout()==5.0`; PING saudável passou. [transport-inspection.json](bk-023-evidence/p2-remediation/transport-inspection.json) contém valores e hashes dos trechos instalados examinados.

Quatro segundos reaproveitam o orçamento existente `broker_connection_timeout=4`. Cinco segundos cobrem o BRPOP real de um segundo mais quatro segundos de margem, muito acima da latência Redis saudável medida no C16. Não é limite de duração da task. O consumer assíncrono também depende do poller, por isso foi validado por execução.

O producer mantém três retries, intervalos 0/0,2/0,4 s, além da tentativa inicial. Para planejamento, quatro tentativas com uma conexão de até 4 s e uma leitura de até 5 s representam 36,6 s incluindo esses intervalos; se cada tentativa precisar de handshake e leitura de comando, o componente correspondente passa a 56,6 s. São envelopes condicionais de I/O, não limite total: declaração de filas pode envolver mais comandos, existem camadas de reconexão, pool, DNS, escalonamento e latência local. Nenhum desses parâmetros foi alterado para fabricar um SLA. O caso silencioso testado terminou no primeiro handshake, próximo do limite de leitura de 5 s. Reconexão usa os intervalos existentes do Kombu; visibility timeout produtivo permanece 3600 s e o transporte Redis não suporta heartbeats AMQP.

## 9. Publisher Compatibility

S-20–S-25 e C16 passaram na rodada P2 final. Conexão recusada preserva best-effort; broker silencioso termina pelo transporte; `/process/` republica; mensagem publicada antes do worker é consumida após sua inicialização; falha específica da segunda publicação preserva READY sem chunks e recupera por `index_documents`; chat indexado funciona com broker indisponível e cache separado funcionando. Não houve invocação direta de task para substituir a publicação desses fluxos.

## 10. Consumer Compatibility

C16 exercitou 12 ciclos BRPOP em idle durante mais de 12 s, acima de duas vezes o socket timeout; nenhum erro espúrio nesse trecho. BRPOP efetivo foi 1 s. Houve upload/consumo após idle, corte de conexões apenas do proxy próprio, reconexão e sequência adicional de três documentos. Dez entregas reais processing/indexing foram observadas. Os detalhes de latência, ciclos e reconexões estão na chave C16 da evidência nativa.

| Controles | Evidência |
|---|---|
| C16-01/02/03/04/05/09 | Consumer real: saudável, idle, BRPOP, depois do idle, reconexão e sequência |
| C16-06/07/08 | S-40 retry, S-41 duplicação/fencing, S-42 exaustão |
| C16-10 | S-22, S-23, S-24 |

Não se usa eager como prova de compatibilidade do consumer.

## 11. At-least-once Limitations

O proxy do controle C16-ambiguous encaminha LPUSH ao Redis e retém a resposta. O publisher relata falha, enquanto consulta independente ao Redis encontra duas mensagens aceitas com o mesmo task ID. O worker processa as entregas e converge para dois chunks finais, posições válidas e processing_attempt 1. Portanto timeout não comprova perda, e confirmação ausente não autoriza recuperação indiscriminada. Não há promessa de entrega exatamente uma vez.

## 12. SY-07 Before

A revisão independente confirmou primeira publicação/consumo, falha transitória, republicação malsucedida, `Reject(requeue=False)`, estado REJECTED, ausência da segunda publicação e documento READY/texto presente/zero chunks. O evento de domínio `retry/retry` não distinguia a intenção do resultado. Recuperação por `index_documents` já existia. Essa semântica de entrega foi preservada.

## 13. SY-07 After

`retry_pending` mantém a mesma decisão de elegibilidade e captura apenas identificadores confiáveis do contexto de domínio. O evento de domínio recebe `retry_status=requested`. O sinal `after_task_publish` confirma `retry_status=published` somente para a mesma task e ID, com retries > 0. `task.retry` informa o estado observado RETRY e só declara publicado após essa confirmação.

No postrun REJECTED, um `Reject(requeue=False)` causado por `kombu.OperationalError`, sem confirmação de publicação e com contexto de retry confiável, gera um único `task.publish_failed`, outcome rejected, `retry_status=publish_failed`, `task_state=REJECTED`, `recovery=reindex` para indexação. A tentativa é a que executava; a publicação bem-sucedida registra a próxima tentativa. Nenhuma segunda publicação ou compensação foi acrescentada.

S-44 exige por asserção `states == ["REJECTED"]`, publish inicial concluído, tentativa real de republicar, erro de transporte, ausência de `after_publish` do retry, ausência da mensagem original em unacked, fila vazia, READY/texto preservado/zero chunks, evento com IDs/correlação/instituição confiáveis e recuperação com chunks corretos. S-40 e o controle unitário negativo garantem que retry publicado não recebe falso evento de falha. [scenarios-native.json](bk-023-evidence/p2-remediation/scenarios-native.json), chave S44, inclui o JSON final sanitizado observado.

## 14. Event Contract

`clarus.events/1` preservado: nenhum nome novo de evento, dois campos opcionais com vocabulário fechado (`retry_status`, `task_state`). Registros antigos continuam aceitos sem reinterpretar ausência como sucesso. Leitores estritos antigos precisam ser atualizados junto com o writer antes de ingerir os novos campos; o runbook declara essa condição. Emissor, validador, agregador e testes atuais foram exercitados. O agregador passa a reconhecer a rejeição comprovada como terminal para cobertura, sem labels de IDs/instituição/correlação e sem duplicar `task.failed`/`task.rejected`.

Os inventários históricos BK-020/BK-021/BK-022 e seus hashes não foram repinados. O teste BK-022 continua verificando o produtor histórico fixo. Uma nova versão de inventário **de teste** `clarus.capture-source/bk-023/1` protege a árvore autorizada corrente, inclusive detectando mutação. `verify_bk022_sources --current bk023` verifica os produtores históricos antes de verificar a árvore corrente; seu modo padrão BK-022 continua rejeitando uma árvore que evoluiu. Esse sucessor não constitui aprovação independente do novo produtor.

## 15. Operational Recovery

[jobs.md](architecture/jobs.md) documenta correlação por instituição, documento, generation, processing_attempt e task ID; inspeção de fila/unacked; distinção intenção/publicação; janela operacional sem tarefa legítima em curso; comando existente `python manage.py index_documents --document-id <authorized-document-id>`; validação de chunks, posições, vetores e retrieval. O comando não recebe autorização institucional: o operador deve estabelecer o escopo antes de invocá-lo. READY sem chunks isoladamente não prova perda. Reset concorrente pode tornar a recuperação obsoleta; é necessário conferir o estado novamente.

## 16. Linux Environment

Imagem preparada com Python 3.13-slim, requirements existentes e versões efetivamente usadas Kombu 5.6.2/redis-py 6.4.0. Build com contexto estreito: somente Dockerfile e dois requirements; nenhum diretório pessoal/credencial. Preparação pode acessar repositórios de pacotes. Experimentos não instalam dependências nem acessam repositórios externos.

Cada oráculo usa sua própria rede bridge `--internal`, PostgreSQL/pgvector e Redis tmpfs, sem portas publicadas, worker UID 10001, rootfs read-only, cap-drop ALL, no-new-privileges e sem Docker socket/host PID namespace. Apenas `backend` é montado read-only em `/src/backend`; `.git`, documentação/evidências ignoradas e diretórios pessoais ficam fora do mount. O diretório temporário próprio é o único bind de escrita; seu manifesto tem submount read-only.

O supervisor consulta IDs Docker imutáveis, labels, rede, membros, imagens, mounts e permissões antes de operações e novamente antes de kill/cleanup. No contêiner, o preflight comprova hash do atestado read-only, hostname/ID, mountinfo, UID, owner, endpoints privados exatos, identidade PostgreSQL, Redis run_id/sentinel e fake OpenAI. O processo recebe apenas o atestado, não autoridade Docker. O perfil Windows/P1 permanece separado. Controles negativos recusam IDs/labels/mounts/rede/PIDs alheios ou reutilizados; egresso externo e escrita no código foram negados por execução.

Versões Linux observadas: Python 3.13.18, Django 6.1.2, Celery 5.6.3, Kombu 5.6.2, redis-py 6.4.0, OpenAI 3.39.0. Host Python 3.13.15. Dados adicionais do ambiente e checks ficam no pacote de evidências desta remediação.

## 17. S-43A

[S43A.json](bk-023-evidence/p2-remediation/S43A.json): task documental real, pool `celery.concurrency.prefork`, concorrência 1. Gate na classe SDK identifica task ID, filho, PPID, grupo e start_ticks. A reserva original é observada em Redis antes do SIGKILL do filho corroborado. O principal permanece e emite WorkerLostError. A mensagem desaparece de unacked e da fila; apenas uma execução do ID ocorre durante janela de 42 s, superior a dois visibility timeouts de teste. O estado recuperável é READY/texto/zero chunks. Recuperação operacional produz dois chunks corretos, generation 0/attempt 1. [Eventos selecionados](bk-023-evidence/p2-remediation/S43A-events.json).

O oráculo mantém `acks_late=True`, `acks_on_failure_or_timeout=True`, `reject_on_worker_lost=None` (default efetivo). A ausência de redelivery é uma observação com janela definida, apoiada por ack positivo; não uma prova universal sobre toda forma de crash.

## 18. S-43B

[S43B.json](bk-023-evidence/p2-remediation/S43B.json): preparação distinta, reserva original comprovadamente unacked. SIGKILL atinge o grupo exclusivo do principal e seus filhos, sem shutdown gracioso. Redis é preservado. O supervisor confirma a reserva intacta e espera sua elegibilidade usando o relógio Redis. Um novo worker prefork próprio consome a mensagem restaurada. O gate registra o mesmo ID, redelivered true e attempt 1; não houve retry da aplicação nem nova publicação manual. Conclusão com ack, fila vazia, dois chunks válidos e generation 0/attempt 1. [Eventos selecionados](bk-023-evidence/p2-remediation/S43B-events.json).

Visibility timeout **somente de teste** é 20 s, consistente entre os participantes S-43. É suficiente para as tarefas normais desse fixture, enquanto o crash é controlado antes da conclusão e o novo consumidor inicia após elegibilidade. O watchdog do gate é 40 s. Reserva, elegibilidade, nova reserva e observação estão registradas em tempos Redis. Não se altera a cadência real de `restore_visible`: o novo consumidor começa após elegibilidade, em vez de monkeypatch de QoS. Produção permanece com seu default 3600 s.

## 19. Evidence of Message Identity

S-43B cruza ID original, delivery tag, SHA-256 do body reservado e flag redelivered, antes/depois, além do task.started e do gate do segundo executor. Há exatamente uma publicação de indexação observada, retries=0. O segundo executor continua attempt 1, enquanto S-40 demonstra que retry da aplicação incrementa a tentativa. Igualdade de argumentos, isoladamente, não é usada como prova.

## 20. F-06/F-07/F-08

F-06: asserção executável REJECTED e verificação de retirada do original de unacked. F-07: S-21 passou com o objeto Celery real do Clarus, configuração relevante produtiva e watchdog externo preservado. F-08: mutação isolada em cópia descartável troca `task.publish_failed` por `task.published` no emissor da falha; S-20 falha especificamente com `PUBLISH_FAILURE_EVENT_MISSING`, sem erro de fixture. Após restauração, o mesmo teste passa.

## 21. Regression Matrix

| Seleção desta rodada | Resultado |
|---|---|
| Fase A: transporte, S-20–25, S-40/41/42 | 11 passed / 116,62 s |
| Fase B: S-44/S-40 | 2 passed / 30,58 s |
| P2 final: broker/provider/retry/concorrência + C16 | 28 passed / 240,32 s |
| Domínio, locks/fencing, fontes, observabilidade e métricas | 238 passed / 191,71 s |
| Perfil histórico nativo: jobs, Redis integration, embeddings, geração | 228 passed / 57,87 s |
| Contratos históricos/sucessor e novos controles de eventos | 31 passed / 45,97 s |
| Preflight Windows/Linux, bootstrap e fake | 23 unittest, exit 0; última execução 4,248 s |
| P1 S-01/S-03/S-12 e controles de prontidão | 17 passed / 79,44 s |
| Foundation selecionada + eventos + contratos | 48 passed / 56,56 s |

A seleção exata está em [runs.json](bk-023-evidence/p2-remediation/runs.json). Todos os totais verdes da tabela têm zero failed/errors/skipped/deselected/warnings. Contagens são por rodada e incluem repetições; não devem ser somadas como casos únicos. O número 438 da revisão anterior é evidência composta **histórica**; não é o total desta execução. Não foi executada a suíte global. Os dois perfis de regressão foram escolhidos para preservar os testes históricos que exigem configurações memory/eager e guardas SDK originais, sem apresentar eager como prova sistêmica. A foundation selecionada exclui dois subprocessos históricos não adaptados; a cadeia causal real é coberta pelo adaptador X-01 guardado e pelos cenários de retry desta rodada.

## 22. Mutation Tests

M-R-01 detectada, exit 1 esperado, uma falha de asserção específica; restauração exit 0. SHA-256 original/mutante, seletor e tempo estão em [mutations.json](bk-023-evidence/p2-remediation/mutations.json). O código original do worktree nunca foi substituído pelo mutante. Não foram reexecutadas as oito mutações históricas P2; seus resultados anteriores permanecem como evidência histórica.

## 23. Privacy

S-30/S-31/S-32/S-33/S-40/S-42/S-44 e os controles de eventos exercitam erros sintéticos e conferem as linhas finais formatadas, além da ausência de assistentes/fontes indevidas. Não se usa somente caplog. Os logs JSON Linux foram validados contra `clarus.events/1` e examinados contra marcadores de documento, respostas, credenciais/metadata/exception sintéticas e campos de payload proibidos. [privacy-linux.json](bk-023-evidence/p2-remediation/privacy-linux.json).

Evidências públicas são resumos/linhas sanitizadas. Logs brutos, manifestos com credenciais descartáveis e detalhes operacionais ficam no diretório já ignorado `docs/bk-023-evidence/local-only/`. Os nomes públicos não incluem o nonce que também servia de senha descartável. Paths privados, conteúdo documental, prompts, tokens, SQL e args/kwargs não foram incluídos nos eventos publicados.

## 24. Resource Cleanup

Os oráculos encerram workers e filhos pelo contêiner próprio após nova inspeção; removem somente seus três contêineres, rede vazia própria e raiz temporária com owner/containment/symlink guard. Controles independentes com filho prefork bloqueado verificaram cleanup após assert e após deadline externo: [cleanup-assertion.json](bk-023-evidence/p2-remediation/cleanup-assertion.json), [cleanup-timeout.json](bk-023-evidence/p2-remediation/cleanup-timeout.json). Uma falha de cleanup torna o resultado FAILED, mesmo que o oráculo funcional tenha passado.

O runner P1/P2 encerra seus workers antes de flush/limpeza de mídia. [cleanup-final.json](bk-023-evidence/p2-remediation/cleanup-final.json) confirma zero workers candidatos, zero unacked/pendências antes do descarte, mídia vazia, banco pytest removido e descarte dos dois serviços nativos próprios, imagem Linux própria e raízes temporárias. Permanecem os nove contêineres alheios parados. A auditoria de eventos Docker de 600 s comprova os destroy dos serviços próprios e nenhuma mutação de contêiner alheio nesse intervalo. Nenhum Redis, worker, volume ou contêiner de outro projeto foi desligado, limpo ou removido.

## 25. Tests

Comandos, seletores, contagens, duração e hashes dos logs constam em `runs.json`; logs brutos estão apenas no diretório ignorado. Preparação/execução reproduzível a partir do worktree autorizado:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) backend
$manifest = Get-Content docs/bk-023-evidence/local-only/remediation-manifest-path.txt
python -m tests.run_systemic --manifest $manifest backend/tests/test_systemic_broker.py backend/tests/test_systemic_provider_failures.py backend/tests/test_systemic_retry.py backend/tests/test_systemic_concurrency.py backend/tests/test_systemic_transport.py
python -m tests.run_systemic_prefork --prepare
python -m tests.run_systemic_prefork --only S43A
python -m tests.run_systemic_prefork --only S43B
python -m tests.run_systemic_prefork --cleanup-control assertion
python -m tests.run_systemic_prefork --cleanup-control timeout
python -m tests.run_systemic_mutations --manifest $manifest --package Remediation
python -m unittest tests.test_systemic_preflight tests.test_systemic_bootstrap tests.test_systemic_provider tests.test_systemic_linux_preflight
python -m tests.verify_bk022_sources --current bk023
ruff check .
ruff format --check .
git diff --check
```

O manifesto é criado/identificado pelo bootstrap D-12 existente, com recursos descartáveis comprovados; não se reutiliza ponteiro após cleanup. `--prepare` é fase explícita de preparação, reutiliza somente imagem cuja propriedade seja validada; os experimentos exigem essa imagem pronta. `manage.py check` é executado com `call_command("check")` depois do mesmo configure/install/preflight/django.setup seguro. Não utilizar configurações institucionais para repetir os comandos.

Após o descarte, o registro de preparação da imagem foi arquivado localmente como `linux-build-disposed.json`, preservando seus bytes. Não permanece um registro ativo apontando para imagem/raiz removidas. Uma futura invocação explícita de `--prepare` poderá preparar nova imagem própria; nenhuma infraestrutura foi recriada durante o fechamento. O manifesto nativo disposto foi preservado no arquivo local de evidências; seu ponteiro antigo não deve ser reutilizado.

## 26. Failures and Limitations

Tentativas iniciais Linux falharam por prontidão PostgreSQL transitória, ALLOWED_HOSTS de teste e setsid quando Docker exec já era líder de grupo. Uma tentativa S-43A demonstrou os oráculos de perda/ack, mas falhou na recuperação por instrumentação SDK que assumia current_task fora do Celery. Esses erros foram corrigidos somente no harness; as tentativas vermelhas e seus logs/cleanup foram preservados localmente. A prontidão agora consulta TCP, evitando confundir o servidor temporário de inicialização PostgreSQL com o definitivo. O gate SDK trata também execução síncrona do comando administrativo.

O primeiro teste do novo inventário falhou por normalização CRLF/LF do próprio rascunho novo; somente o sucessor foi normalizado e rechecado, sem alterar pins históricos. Houve uma tentativa inicial S-21 recusada pelo preflight antes de identificar pg_system_id; não foi contada como experimento válido. Uma captura PowerShell exibiu stderr normal de unittest como NativeCommandError; a repetição com captura de exit confirmou 23 testes OK/exit 0.

Limitações residuais: sem backend de resultados; estado REJECTED vem do postrun passivo, corroborado pelo broker. Ausência de redelivery S-43A é limitada à janela descrita e ao ack observado. A compatibilidade de timeouts foi demonstrada nas versões/ambiente registrados, sem afirmar latência de implantação real. Leitores de eventos devem acompanhar a extensão. Nenhuma dessas ressalvas substitui gate ausente.

No fechamento, um assert do observador de cleanup comparava IDs curtos de `docker ps -aq` com IDs imutáveis completos e, por isso, incluía os próprios contêineres no conjunto alheio. O descarte autorizado já havia ocorrido. A conferência foi corrigida por leitura com `--no-trunc`, ausência dos IDs próprios e eventos Docker de destroy, sem recriar recursos nem repetir remoções. Uma captura via Set-Content também exigiu recaptura UTF-8 dos eventos Docker; o primeiro arquivo local foi preservado. Nenhuma dessas falhas de coleta foi tratada como resultado funcional verde. Na conferência de worktrees, a comparação foi refeita preservando o espaço inicial de `git status --short`; os estados correspondem ao inventário inicial.

As primeiras execuções Linux montavam o worktree read-only completo. O mount foi reduzido ao backend antes da repetição final dos dois oráculos e dos controles de cleanup; os resultados finais comprovam também que documentação/evidências locais e `.git` não estão montados. As primeiras execuções válidas são preservadas em `repetitions`, com seus próprios resultados; não substituem as provas da configuração final.

## 27. Acceptance Criteria

| Critério | Classificação | Evidência |
|---|---|---|
| AC-R01 Git | Atendido | HEAD e ancestrais; git-final/preservation |
| AC-R02 P2 | Atendido | Inventário inicial; 17 arquivos históricos conferidos por hash; extensões localizadas |
| AC-R03 SY-01 | Atendido | S21: leitura limitada, HTTP 201, publish_failed |
| AC-R04 Watchdog | Atendido | S21 exige exit 0/conclusão antes de 120 s |
| AC-R05 Publisher | Atendido | S20–25/C16 e P1 |
| AC-R06 Consumer | Atendido | C16 idle, depois do idle e sequência |
| AC-R07 BRPOP | Atendido | 12 ciclos reais; timeout 1; sem erro espúrio em idle |
| AC-R08 Recovery | Atendido | S22/S24/S44; S43A comando existente |
| AC-R09 At-least-once | Atendido | LPUSH aceito/resposta perdida/duplicatas convergem; runbook |
| AC-R10 Retry | Atendido | S40/42 e testes históricos; política intacta |
| AC-R11 SY-07 | Atendido | requested/published/publish_failed distinguíveis |
| AC-R12 Republicação | Atendido | S44 erro de transporte e JSON terminal observado |
| AC-R13 REJECTED | Atendido | Asserção específica e broker sem original reservado |
| AC-R14 Eventos | Atendido | Campos opcionais fechados; 48 controles foundation/contratos; seção 14 |
| AC-R15 Privacidade | Atendido | JSON final nativo/Linux validado; marcadores ausentes |
| AC-R16 Runbook | Atendido | jobs.md, recuperação delimitada e verificação de concorrência |
| AC-R17 Linux | Atendido | Contêiner real, dependências e prefork nos dois oráculos |
| AC-R18 D-12 | Atendido | 23 controles; perfil específico e verificação real de mounts/egresso/PIDs |
| AC-R19 S43A | Atendido | Filho SIGKILL, WorkerLostError e ack positivo |
| AC-R20 Sem redelivery A | Atendido | Ack e 42 s de observação, uma execução |
| AC-R21 S43B | Atendido | SIGKILL do principal/grupo exclusivo |
| AC-R22 Sem ack B | Atendido | Reserva original unacked antes/depois da morte |
| AC-R23 Redelivery B | Atendido | Mesmo ID/tag/body, redelivered true, novo executor |
| AC-R24 Sem falso positivo | Atendido | Uma publicação, retries=0, attempt 1; sem shutdown gracioso |
| AC-R25 Integridade | Atendido | Vetores/textos/posições/instituição, generation/attempt e fencing |
| AC-R26 F07 | Atendido | App Celery real em S21, executado e repetido |
| AC-R27 F08 | Atendido | M-R-01 detectada por asserção, restauração verde |
| AC-R28 Regressões | Atendido | Rodadas direcionadas verdes; vermelhos iniciais diagnosticados |
| AC-R29 Escopo | Atendido | Somente cinco módulos produtivos autorizados |
| AC-R30 P3/P4 | Atendido | Nenhum trabalho posterior antecipado |
| AC-R31 Ambiente | Atendido | Propriedade validada; cleanup-final e eventos Docker |
| AC-R32 Git final | Atendido | Staging vazio; HEAD intacto; estados protegidos preservados |
| AC-R33 Relatório | Atendido | Relatório, inventários, resultados, hashes e logs locais necessários |

## 28. Gates

| Gate | Classificação | Prova |
|---|---|---|
| G-01 SY-01 | Atendido | S21 concluído pelo transporte; S20/22 e inspeção de socket |
| G-02 Consumer | Atendido | C16 real, BRPOP/idle/reconexão; S40–42 e S22–24 |
| G-03 SY-07 | Atendido | S44 REJECTED/recovery; S40 saudável; controle negativo; política intacta |
| G-04 S43A | Atendido | S43A.json + eventos WorkerLostError/ack/janela sem redelivery |
| G-05 S43B | Atendido | S43B.json + mesma reserva, crash principal, redelivery sem publish manual |
| G-06 Segurança | Atendido | Preflight Windows/Linux, negativas, egresso, mounts, PID e cleanup |
| G-07 Regressões | Atendido | runs.json/checks.json; sem regressão relevante não diagnosticada |
| G-08 Git | Atendido | initial/preservation/git-final; quatro commits P1 e P2 local preservados |

## 29. Files Changed

O inventário exato está em [git-final.json](bk-023-evidence/p2-remediation/git-final.json), com classificação e hashes por arquivo. Arquivos P2 anteriores não relacionados permanecem intactos. Arquivos de implementação desta remediação:

| Arquivo (relativo a backend, salvo docs) | Justificativa |
|---|---|
| config/settings/base.py | D-16, duas opções de transporte |
| config/observability/events.py | Vocabulário opcional fechado |
| config/observability/operations.py | Intenção e identificadores de domínio confiáveis |
| config/observability/celery_signals.py | Confirmação e rejeição real da republicação |
| config/observability/metrics.py | Cobertura terminal de rejeição comprovada |
| tests/systemic_p2_http.py | S21 com app real |
| tests/systemic_p2_support.py | Proxy de resposta perdida e tracing passivo de BRPOP |
| tests/test_systemic_broker.py | S21 corrigido e asserção sensível de publicação |
| tests/test_systemic_retry.py | S40 confirmação; S44 REJECTED/unacked/eventos |
| tests/test_systemic_transport.py | Dois controles C16 de consumer e entrega ambígua |
| tests/test_observability_retry_publication.py | Cardinalidade, semântica, contexto, privacidade e leitores |
| tests/systemic_support.py | Dispatch explícito do perfil Linux sem alterar o perfil P1 |
| tests/systemic_provider.py | Whitelist Linux corroborada e gate com identidade de executor |
| tests/systemic_linux_support.py | Validação de rede/mounts/propriedade/namespace/PID |
| tests/systemic_linux_settings.py | Configuração exclusivamente S43, visibility 20 s |
| tests/systemic_linux_worker.py | Bootstrap real prefork, readiness e publicações passivas |
| tests/systemic_linux_driver.py | API/pipeline/status/kill guardado/recuperação/integridade |
| tests/run_systemic_prefork.py | Supervisor externo, preparação estreita e cleanup own-only |
| tests/systemic_linux/Dockerfile | Imagem descartável sem instalação global |
| tests/test_systemic_linux_preflight.py | Negativas de recursos, mounts, redes e PIDs |
| tests/run_systemic_mutations.py | Pacote Remediation isolado, sem reescrever resultados P1/P2 |
| tests/bk023_capture_contract.py | Verificador do sucessor versionado corrente |
| tests/fixtures/bk023_capture_v1.json | Inventário fixo novo; pins anteriores intactos |
| tests/test_bk023_capture_contract.py | Sucessor corrente, rejeição de mutação e pin antigo |
| tests/test_bk022_capture_contract.py | Conferência do produtor histórico fixo, sem repin |
| tests/verify_bk022_sources.py | Seleção corrente explícita, mantendo verificações históricas |
| docs/architecture/jobs.md | Timeouts, ambiguidade e recuperação operacional existente |
| docs/bk-023-p2-remediation-report.md | Entrega focal para revisão |
| docs/bk-023-evidence/p2-remediation/* | Resumos sanitizados, execuções, controles, inventários e hashes; lista exata em git-final |

## 30. Git Final State

Branch e HEAD permanecem os da seção 2. Staging vazio, sem commit/push/PR. Estados dos worktrees presentes correspondem ao inventário inicial; registros de worktrees ausentes/prunable foram preservados. Os relatórios/evidências originais P2 e pin BK-022 conferidos mantêm os hashes iniciais: [preservation.json](bk-023-evidence/p2-remediation/preservation.json). Não foram removidos locks nem metadados administrativos. A organização dos commits permanece reservada à revisão independente.

## 31. Open Findings

SY-01: remediado por limites de I/O e controles positivos publisher/consumer. SY-07: comportamento de entrega preservado e explicitamente documentado; falha de republicação continua podendo exigir recuperação operacional. F-03: intenção e resultado distinguíveis. F-04: dois oráculos prefork demonstrados. F-06/F-07/F-08 tratados focalmente. A revisão independente final e as decisões D-05/06/10/11/13/14 continuam pendentes. Não se declara encerramento integral do BK-023 nem aprovação independente P2.

Auditoria explícita de falsos positivos, seguindo a numeração do briefing:

| Nº | Resposta e fundamento |
|---|---|
| 1 | Sim: TCP aceito, 14 bytes, nenhuma resposta |
| 2 | Sim: transporte concluiu; watchdog não matou o processo |
| 3 | Sim: kwargs redis-py e socket conectado inspecionados |
| 4 | Sim: config.celery.app real |
| 5 | Sim: idle observado por ciclos BRPOP |
| 6 | Sim: timeout BRPOP 1 e entregas reais |
| 7 | Sim: documento depois do idle e sequência adicional |
| 8 | Sim, há ambiguidade; o controle demonstra aceitação mesmo com timeout e o runbook a preserva |
| 9 | Sim: S40, mesmo task ID, nova publicação e tentativa 2 |
| 10 | Sim: Reject/requeue/política preservados |
| 11 | Sim: before_publish do retry seguido de transporte recusado; primeiro publish confirmado |
| 12 | Sim: REJECTED exigido por asserção |
| 13 | Sim: requested/published/publish_failed |
| 14 | Não: sucesso novo depende de after_task_publish; evento histórico sem campo permanece ambíguo |
| 15 | Não: JSON final validado e marcadores ausentes |
| 16 | Não: runbook proíbe recuperação com indexação/retry legítimos ou publicação incerta |
| 17 | Sim: rede interna, tmpfs, sem portas externas |
| 18 | Sim: IDs/labels/rede/mounts e corroboradores locais |
| 19 | Nenhum foi operado; somente inventário read-only dos contêineres alheios |
| 20 | Sim: PID/PPID/PGID/start_ticks do filho conferidos antes do sinal |
| 21 | Sim: WorkerLostError com o ID da task |
| 22 | Sim: ack positivo e janela de 42 s sem segunda execução |
| 23 | Sim: SIGKILL do grupo exclusivo do principal, diferente da morte do filho |
| 24 | Sim: unacked original consultado antes/depois da morte |
| 25 | Sim: Redis preservado até redelivery/ack final |
| 26 | Sim: ID/tag/body SHA e redelivered conferidos |
| 27 | Não em S43B: exatamente um publish de indexação; recuperação manual de S43A ocorre depois de seu oráculo |
| 28 | Não: morte abrupta via SIGKILL; shutdown gracioso não foi o gatilho |
| 29 | Sim: somente perfil S43 usa 20 s |
| 30 | Sim: estados/attempt/generation/chunks e testes de fencing válidos |
| 31 | Não nos resultados finais: erros anteriores de fixture/coleta são separados e diagnosticados |
| 32 | Não: runner fail-closed para ausência de infraestrutura/skips; zero skips nas seleções |
| 33 | Não: somente D16/D17 em produção |
| 34 | Sim: P2 estendido; documentação/evidências anteriores preservadas por hash |
| 35 | Sim: quatro ancestrais P1 intactos |
| 36 | Sim: nenhuma escrita dirigida aos demais worktrees; estados iniciais conferidos |

## 32. Recommendation

**BK-023 P2 REMEDIATION COMPLETE — READY FOR INDEPENDENT FINAL REVIEW**

Recomenda-se revisão independente final do Claude Code dos cinco módulos produtivos, extensão de contrato de eventos/inventário, traces dos dois oráculos e controles negativos de segurança. Não há gate essencial sem demonstração nesta entrega. O comportamento residual de perda após rejeição continua explicitamente operacional, conforme D-17; timeouts continuam compatíveis com entrega ambígua e at-least-once. Nenhuma aprovação independente é antecipada.
