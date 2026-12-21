# BK-024 P4 — Reconciliação durável de documentos

## Escopo e decisão

A remediação D41–D48 mantém o transporte Redis padrão do Kombu. Sob OOM, o `BRPOP` já removeu a entrega quando a transação `ZADD`/`HSET` pode falhar. A recuperação atua no trabalho persistido no PostgreSQL. A entrega continua at-least-once e seu ID antigo pode desaparecer do broker. Os controles históricos do P4 demonstraram que o AOF e o visibility timeout não recriam uma entrega ausente de `unacked`. [Runbook do P4](bk-024-p4-valkey-celery.md)

| Decisão | Implementação local |
| --- | --- |
| D41 | A reconciliação recupera extração pendente e indexação explicitamente pendente. Geração, tentativa, revisão e claim isolam escritas obsoletas. |
| D42 | As migrations `documents.0007_document_recovery` e `0008_document_recovery_exhaustion` alteram apenas `documents_document`. Reusam o acesso `SELECT,INSERT,UPDATE,DELETE` de `clarus_app`. |
| D43 | R1 pode republicar extração pendente. R2 pode republicar indexação sem claim. R3 sinaliza extração antiga em PROCESSING e indexação antiga em execução. |
| D44 | `manage.py reconcile_jobs` pode rodar uma vez ou periodicamente no perfil local `reconciliation`, a partir do PostgreSQL e fora do Celery Beat. |
| D45 | Limiares configuráveis, teto persistente por documento, um intento ativo por documento, limite de trabalho por ciclo e limite por instituição. |
| D46 | Seleção com locks curtos, envio fora da transação, lease com UUID, ID estável e confirmação condicional. |
| D47 | Supervisor local reexecuta o processo Celery com atraso progressivo. O scheduler local fornece heartbeat e healthcheck independentes do broker. |
| D48 | SH-09 permanece. Um teto financeiro contratual exigirá admissão atômica antes de produção. |

## Estados e invariantes

- A reconciliação grava o intento e debita o orçamento na mesma transação. R1 mantém a geração e o vínculo do arquivo. R2 mantém a tentativa de processamento e a revisão de índice. A entrega inicial e as cópias recuperadas da mesma unidade de trabalho continuam aceitáveis até o claim. As cópias de reconciliação repetem o mesmo UUID. Reset de processamento, troca de arquivo e nova revisão de índice invalidam entregas correspondentes ao estado anterior.
- O candidato R1 deve estar PENDING, com vínculo a um arquivo e sem recuperação ainda aguardando tentativa de publicação. O prazo usa o mais recente entre `updated_at` e o timestamp do vínculo. A existência do objeto é sondada antes do lock. A identidade do arquivo, o estado e o prazo são novamente comparados sob lock. O objeto ainda pode desaparecer antes da leitura pelo worker.
- A extração persiste `index_status=pending` e `index_since` junto da transição para READY. A extração vazia, conteúdo descartado e limites inválidos terminam FAILED. READY legado com `index_status` vazio e sem chunks entra apenas no contador de diagnóstico. R2 requer a marca pendente, `processed_at`, ausência de chunks e a idade mínima.
- O primeiro claim da extração muda PENDING para PROCESSING sob lock e registra o ID da tarefa Celery. Uma entrega de recuperação verifica também o UUID persistido do intento. PROCESSING aceita retry ou redelivery nativo da tarefa que fez o claim, com fallback para claims anteriores à migration 0008 que ainda possuem ID nulo. A tentativa mais recente cerca as escritas de uma execução anterior.
- A primeira execução que aceita uma revisão de indexação marca RUNNING e obtém um token de claim. A troca dos chunks exige a tentativa e o token atuais, sob lock, e confirma DONE junto da troca. Uma duplicata comum encontra a revisão em execução ou concluída e termina sem nova chamada ao provider.
- Redelivery nativo sinalizado pelo broker pode retomar a mesma revisão. Esse caso troca o token de claim e debita o teto persistente, pois pode executar o provider novamente. A escrita da execução antiga usa o token anterior e fica obsoleta. O reconciliador diagnostica claims RUNNING antigos, mantendo a política de nenhuma republicação R3.
- Indexador síncrono existente pode reindexar um resultado concluído. Seu claim inicia outra revisão, invalidando a publicação antiga. Um RUNNING já tomado continua cercado até conclusão, redelivery nativo ou reprocessamento autorizado.
- A falha de envio reusa o slot e o UUID com backoff. Após um aceite seguido de outra janela vencida sem claim, uma nova recuperação debita o orçamento e reusa o UUID existente. Depois do último aceite e da janela correspondente, o reconciliador registra `recovery_exhausted_at`, libera o slot institucional e conserva o UUID para entregas tardias. A contagem vale por toda a vida do documento, inclusive após reset.

## Publicação e concorrência

| Fase persistida | Campos relevantes e transição |
| --- | --- |
| Sem intento | `recovery_kind` vazio. `recovery_count` permanece durante a vida do documento. |
| Devido | `recovery_kind`, UUID da tarefa, débito e `recovery_due_at` gravados junto do estado pendente existente. |
| Em publicação | O reconciliador assume o intento por lease, com UUID novo e prazo em `recovery_due_at`. O commit libera locks antes da rede. |
| Falha de envio | A atualização por ID e lease libera a lease, incrementa `recovery_publish_failures` e avança a próxima tentativa com backoff. O orçamento do documento não muda. |
| Instituição ocupada (P7) | Antes do envio de uma extração, a revalidação encontra o lock da instituição em uso ou a instituição desativada. Nada chega ao broker. A atualização por ID e lease libera só a lease e marca nova tentativa após `backoff_seconds`. Orçamento, falhas, UUID, geração e `recovery_dispatched` não mudam. O ciclo conta o caso em `lease_released`. Se o documento também estiver bloqueado, a lease expira como antes. |
| Aceito pelo produtor | O mesmo CAS marca `recovery_published=true` e usa a janela R1 ou R2 para detectar outra perda. O worker pode ter consumido e encerrado o intento antes deste CAS. |
| Esgotado | `recovery_exhausted_at` marca o incidente e preserva a identidade da última publicação. O evento ocorre uma vez por pendência. O contador `exhausted` continua visível em cada ciclo, e `newly_exhausted` conta as novas marcações. |
| Reclamado ou substituído | Claim do worker ou reset explícito limpa o intento. Resultado de publicação tardio com UUID de lease anterior é descartado. |

A alocação serializa a contagem de slots por instituição com um lock `NO KEY UPDATE SKIP LOCKED` sobre a instituição, seguido de lock no documento. Um reconciliador de outra instituição pode progredir. A lease de envio tem lock apenas no documento. As consultas ordenam candidatos antigos e tentativas de publicação vencidas. O backoff tira falhas repetidas da cabeça da fila. Com capacidade suficiente, ciclos subsequentes podem atender registros pulados. Contenção contínua, taxa de chegada superior à capacidade ou indisponibilidade prolongada causam atraso e devem aparecer nos diagnósticos. [SELECT e SKIP LOCKED no PostgreSQL](https://www.postgresql.org/docs/18/sql-select.html)

Se houver crash antes do commit, o débito e o intento são revertidos juntos. Após commit, outro processo pode assumir a mesma publicação. Se houver aceite antes do crash, a lease expira e outro processo pode enviar o mesmo ID. O Celery usa seu transporte normal. O PostgreSQL coordena a segurança da aplicação mesmo quando o broker recebe o ID mais de uma vez.

## Execução e limites

Use o stack descartável e os certificados do [runbook do P4](bk-024-p4-valkey-celery.md). Com `compose` apontando para o projeto P4, execute como identidade `clarus_app`.

```bash
compose exec -T api python manage.py reconcile_jobs --dry-run
compose exec -T api python manage.py reconcile_jobs --institution-id 10 --limit 5
compose --profile reconciliation up -d --no-deps reconciler
compose exec -T reconciler python /opt/clarus/reconcile_periodic.py --health
```

O seletor institucional é opcional e restringe todas as consultas do comando. Use um ID autorizado na operação. Os argumentos recebem os equivalentes `CLARUS_RECONCILE_*` do ambiente, por exemplo `CLARUS_RECONCILE_PENDING_SECONDS`. Defina `CLARUS_RECONCILE_MAX_RECOVERIES` tanto no worker quanto no agendador se alterar o teto que também limita redelivery nativo de indexação. O perfil Compose pode receber essas variáveis por um override local. O timeout do launcher encerra um subprocesso bloqueado após orçamento mais 10 s. O prazo do comando avulso deixa de iniciar novo trabalho após o orçamento. As operações de I/O em curso usam os timeouts existentes do broker.

Para reproduzir P4-F01, use um projeto novo com fila vazia, API ativa e worker parado. O probe [recovery_loss.py](../deploy/bk024-p4/recovery_loss.py) usa o mesmo contêiner, mounts e variáveis do `probes.py` descrito no runbook do Valkey. Execute `loss process` para extração ou `loss index` para indexação, em rodadas separadas. Guarde o ID interno devolvido pelo probe. Sob OOM, execute `reconcile_jobs` com os limiares sintéticos de 1 s para observar a gravação do intento e a falha da publicação. Execute `relief process` para restabelecer a memória e confirmar que o transporte não restaura a entrega. Após o backoff, execute o comando novamente e inicie o worker. O probe `verify <id>` valida os chunks e confirma que o intento voltou a vazio. Para observar o disparo periódico, inicie o perfil `reconciliation` em lugar desse segundo acionamento avulso. Use os limiares sintéticos apenas no projeto de prova.

| Parâmetro | Default local e base |
| --- | --- |
| T_pend e T_index | 180 s. Margem sobre os 94,59 s observados na recuperação nativa na rodada P4 inicial e sobre as durações sintéticas de indexação. |
| Intervalo de varredura | 30 s. Equilibra descoberta de perda com leituras no banco. |
| Backoff de publicação | 5 s, exponencial até 120 s. A conta de falhas de envio fica separada do teto de trabalho. |
| Teto de recuperações | 3 por documento, incluindo repetição nativa de claim de índice. Limite de custo experimental. |
| Limite por ciclo / instituição | 25 operações por ciclo, até 5 por instituição por ciclo e até 5 intentos ativos por instituição entre candidatos novos concorrentes. Um máximo de um intento por documento. |
| Idade de alerta | 600 s. A extração ou indexação em execução continua em diagnóstico. |
| Lease / orçamento avulso | 60 s / 45 s, com reserva para I/O e encerramento do launcher. |
| Retenção | Campos do intento até claim ou cancelamento, inclusive após esgotamento. A contagem fica até excluir o documento. Eventos auditáveis têm a retenção da operação BK-022. |

### Atraso, perda e esgotamento

O PostgreSQL registra a idade, o aceite informado pelo produtor e o claim. A profundidade da fila, a disponibilidade do broker e os heartbeats dos workers servem a diagnóstico operacional. Eles são insuficientes para identificar uma entrega específica no intervalo entre `BRPOP` e `unacked`, ou quando um worker ocupado deixa de responder. Adiar republicações com base nesses sinais poderia adiar também a recuperação de uma perda real. A política usa os limiares existentes e limita cópias com o orçamento persistente.

- Se o broker ficar indisponível, uma publicação ainda sem confirmação continua agendada com backoff, mesmo no último débito. Cópias previamente aceitas seguem válidas enquanto o documento continua elegível.
- Se houver uma entrega válida pendente ao esgotar o teto, o worker pode reclamá-la quando voltar. Ciclos seguintes deixam o mesmo marcador e o mesmo UUID disponíveis para diagnóstico, sem republicar.
- Se todas as entregas aceitas desaparecerem, a conclusão automática termina no limite aprovado. O documento permanece PENDING, ou READY com índice PENDING, e fica localizável pelo evento `recovery_exhausted` e pela coluna `recovery_exhausted_at`. Um intento que a versão anterior já aposentou perdeu seu UUID e também entra nesse diagnóstico.

Para tratar um incidente, confirme a identidade interna, a instituição e o estado atual. Consulte a saúde do worker e do broker, corrija a indisponibilidade e monitore a conclusão se a entrega puder ser drenada. Se a entrega desapareceu ou a drenagem ficou sem progresso, a administração autorizada pode solicitar `POST /api/documents/<id>/process/`. A requisição gera trabalho novo para o arquivo atual e refaz também a indexação. Confirme `202` e `X-Clarus-Task-Publication: published` e acompanhe READY com índice concluído. Em caso de `503 task_publication_unconfirmed`, confirme o estado persistido e a saúde do broker antes de repetir a ação. A contagem de recuperações fica intacta em ambos os casos.

Para localizar incidentes persistentes mesmo após reinício ou rotação dos logs, use uma consulta com escopo institucional e acesso autorizado.

```sql
SELECT id, status, index_status, recovery_count, recovery_task_id,
       recovery_exhausted_at
FROM documents_document
WHERE institution_id = :institution_id AND recovery_exhausted_at IS NOT NULL
ORDER BY recovery_exhausted_at, id;
```

O tempo de 12 minutos serve como hipótese de avaliação. Amostras locais controladas não estimam p99 de produção. Nenhum timeout do Celery, incluindo `task_time_limit`, foi introduzido ou encurtado. A adoção de recuperação automática para claims de extração PROCESSING requer limite comprovado de duração, lease ou heartbeat com margem, fencing e novas provas de SIGKILL, concorrência e custo.

## Grants, supervisão e observabilidade

O plano P1-F03 foi conferido antes da migration. A tabela permanece propriedade de `clarus_owner`, `clarus_app` recebe as permissões existentes e não tem CREATE no schema. Execute `migrate` com a role de owner, e verifique grants após a atualização. Nenhuma tabela ou sequência foi acrescentada. Os filtros reusam índices de instituição, arquivo e chunks. A ausência de índice novo fica sujeita a planos e volume de produção.

O supervisor local registra a saída e o atraso antes de reiniciar o processo Celery. As tentativas começam em 1 s e crescem até uma por minuto em falhas consecutivas. Um processo que permanece 60 s reinicia o orçamento de espera. Uma solicitação de SIGTERM é encaminhada ao Celery para encerramento gracioso. A supervisão do contêiner usa `on-failure:6`. [Políticas de restart Docker](https://docs.docker.com/engine/containers/start-containers-automatically/)

O reconciliador escreve heartbeat depois de um ciclo concluído e fornece healthcheck que falha na ausência do arquivo ou no atraso acima de duas janelas. O Compose expõe o estado unhealthy e os logs indicam falhas de ciclo. A execução futura exige um monitor que alerte sobre container ausente, unhealthy, heartbeat vencido, OOM e trabalho antigo. Este perfil local utiliza PostgreSQL como fonte de estado mesmo com Valkey indisponível.

Os eventos `document.reconciliation` registram ciclo, candidato, intento persistido, publicação, falha temporária, OOM, teto e trabalho acima da janela. Nos eventos de documento e de publicação, registre IDs internos de documento e instituição quando conhecidos. Preserve os rótulos históricos de BK-022 e evite registrar corpo da tarefa, textos, arquivos, vetores e URLs com credenciais.

SH-09 mantém a admissão aproximada observada de 3/8 para 1/h. AOF mantém os contadores testados em reinício e o cache recusa novas admissões sob OOM. O reconciliador executa o pipeline documental autorizado, com recuperação limitada por documento e instituição. Essas regras não convertem uma janela aproximada em teto financeiro.

## Revisão e evidências

A matriz registra ensaios locais com PostgreSQL 18.7, pgvector 0.8.6, Valkey 8.1.13 em `linux/amd64` e os clientes pinados Celery 5.6.3, Kombu 5.6.2 e redis-py 6.4.0. O manifesto do Valkey é `sha256:714a930c76d0122f7233ef9a8a86341156e08db5cbeecb3ba8ca745d4e41d7cf`.

| Ensaio | Resultado observado |
| --- | --- |
| Consumidor Kombu real com OOM na reserva | A extração e o índice desapareceram da fila, de `unacked` e de seu índice. Sem `/process/`, ambos terminaram READY, com um chunk, tentativa 1 e uma recuperação persistida. Desde o início do alívio, foram 16,61 s para extração e 15,33 s para índice, com limiares de 1 s no ensaio. |
| Crash antes e depois do commit | Processos morreram com códigos 91 e 92. O primeiro deixou geração 0, contador 0 e ID vazio. O segundo deixou geração 1, contador 1 e o ID devido sobrevivente. |
| Falhas antes do aceite | Credencial inválida, hostname do certificado incorreto e broker parado produziram três falhas. O UUID e o contador de trabalho ficaram fixos. |
| Crash após aceite do broker | Processo morreu com código 93 e deixou a lease registrada. Uma nova execução retomou o ID após expiração. O worker consumiu as entregas e o documento terminou com uma tentativa persistida, um chunk e uma recuperação. |
| Concorrência e estados | Testes PostgreSQL cobrem reconciliadores concorrentes, locks pulados, duas instituições, lease obsoleta, ausência de arquivo, PENDING recente, legado sem chunks, esgotamento e diagnósticos de trabalho em andamento. Geração, attempt, revisão e token protegem os commits concorrentes. |
| Supervisor e AOF | Depois da perda confirmada por um consumidor Kombu, o Celery real encerrou por OOM duas vezes, com intervalos de restart de 1 s e 2 s. O reinício do broker com AOF manteve a entrega ausente. O reconciliador periódico retomou o trabalho e o documento terminou READY em 16,08 s desde o início do alívio. O healthcheck detectou ausência de heartbeat antes do primeiro ciclo. |
| SIGTERM | Encerramento em 7,33 s, depois de concluir a indexação de 16 chunks. Fila e `unacked` ficaram vazios. |
| SIGKILL | Saída em 0,40 s. A mensagem permaneceu em `unacked`. O mesmo ID voltou a executar 97,00 s após o sinal, o documento atingiu READY com 1.200 chunks verificados e a fila voltou a esvaziar. O `visibility_timeout` do ensaio foi 20 s. |

O smoke com IA sintética terminou no stack Valkey. A regressão de CI R1 concluiu 146 testes Python, uma verificação de fontes e 224 testes JavaScript com Node 24. A R2 concluiu 209 testes e a R3 concluiu 43 testes sistêmicos e quatro integrações históricas, todos com código de saída 0. A bateria especializada concluiu 266 testes, com uma exclusão. Os harnesses P1 e P2 passaram, assim como migrações, verificação de grants, Ruff e formatação. A primeira rodada R3 registrou cinco falhas em S18, C16, S14 e S15. Na segunda restou S18, cuja expectativa antiga exigia substituir chunks ou fazer novo embedding numa entrega duplicada. A rodada final exige prova de consumo das duas entregas, manutenção dos chunks concluídos e ausência de novas chamadas de embedding. A regressão de CI R3 é distinta do diagnóstico R3 de D43.

A revisão independente deve inspecionar o predicado de elegibilidade para R1/R2, o orçamento em reprises, o retorno de publicação antiga depois de uma lease vencida e o momento em que um claim RUNNING pode ser retomado. Deve repetir os ensaios de perda antes de `unacked`, com os clientes do lockfile, e observar a recuperação sem requisição a `/process/`.

Na remediação de P4R-F01, o cenário com worker desligado foi reproduzido antes da alteração. A fila drenou quatro entregas obsoletas e o documento permaneceu PENDING. Depois da alteração, cinco ciclos com o worker desligado mantiveram a geração e o UUID da recuperação. O documento concluiu com uma tentativa e um chunk quando o worker voltou. Com o worker ocupado, a fila chegou a sete entregas e também foi drenada. Nos dois casos o teto ficou em três. Perdidas as quatro entregas do ensaio por OOM, o ciclo gravou um único esgotamento e o reprocessamento administrativo concluiu com a contagem ainda em três. O ensaio com limiar de 180 s e ciclo de 30 s recuperou uma perda real automaticamente em 180,45 s de observação.

O verificador `--current bk024` usa o candidato `/3` com 58 raízes, 207 arquivos e 70 referências dinâmicas. O digest canônico é `f1c9ab0da081468963bdaee466a429cf36d9f2239da6298899528c985950314d`. O inventário inclui as duas migrations de recuperação, o comando, o supervisor, o launcher periódico, `recovery_loss.py` e `probes.py`. `--historical-only` confirma o `/2` no HEAD histórico `8845d4faa08db77a64280ed2dbd7dba5efa1be69`, com digest `8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97`, e os contratos anteriores. P3-N04 inclui testes adversariais dos aliases de `include`, inclusive com hashes dos chamadores atualizados. A decisão de aceite e o congelamento do `/3` dependem da revisão independente.
