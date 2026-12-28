# BK-024 P4 — Valkey, TLS, ACL e recuperação Celery

Este runbook registra a primeira rodada D32–D35, encerrada como `PARTIAL` após a perda de uma entrega aceita durante a reserva sob OOM. A [remediação D41–D48](bk-024-p4-reconciliacao.md) registra a recuperação posterior com PostgreSQL e o estado do candidato atualizado.

## Referência e topologia

O overlay [compose.bk024-p4.yaml](../compose.bk024-p4.yaml) usa `docker.io/valkey/valkey:8.1.13`, publicado em 09/12/2026. O índice oficial tem digest `sha256:d7fbb828d41b0d6859be1f33d53f65b5f7c3f07a4052e6b83b3b3664d2f147cd`. O overlay fixa o manifesto OCI efetivamente executado em `linux/amd64`, `sha256:714a930c76d0122f7233ef9a8a86341156e08db5cbeecb3ba8ca745d4e41d7cf`. `INFO server` reportou Valkey 8.1.13, 64 bits e `redis_version:7.2.4` como identificação de compatibilidade. [Release oficial](https://valkey.io/download/releases/v8-1-13/)

| Serviço | Função e namespace | Memória local | Estado local |
| --- | --- | --- | --- |
| `broker` | Fila `celery`, bindings, índices de entrega pendente e canais Kombu em `clarus:broker:`, DB 0 | 32 MiB, `noeviction` | `tmpfs`, sem snapshots ou AOF |
| `cache` | Cache Django, incluindo throttling e probe de prontidão em `clarus:1:*`, DB 0 | 24 MiB, `noeviction` | AOF com `appendfsync always` em diretório descartável privado. Conserva chaves com TTL após reinício do contêiner no mesmo projeto |
| PostgreSQL | Documento, arquivo registrado, geração, tentativa e chunks com embeddings | Perfil local BK-024 | Volume do projeto descartável |
| Result backend | `DisabledBackend`, com `task_ignore_result=True` | — | Estado funcional e evidência de processamento no PostgreSQL e na telemetria BK-022 |

O Compose usa a rede interna do projeto, sem publicar portas do API, broker ou cache. Cada Valkey tem limite de contêiner de 128 MiB, além do limite interno, para buffers e demais alocações do processo. Os valores servem ao ensaio. A necessidade de retenção do broker, recuperação após perda de instância e retenção de janelas de segurança após perda do armazenamento do cache precisam de decisão de implantação. AOF em disco local foi testado apenas dentro do mesmo projeto.

Os clientes efetivos do contêiner são Celery **5.6.3**, Kombu **5.6.2** e redis-py **6.4.0**. A `.venv` do host tinha Celery 5.6.3, Kombu 5.7.0 e redis-py 8.2.0. O smoke do overlay usa o lockfile. O overlay de dependências usado em regressões no host ficou em diretório temporário. Os pins do projeto seguem as versões aprovadas.

## TLS e ACL

O runtime de produção exige `rediss://` para `CELERY_BROKER_URL` e `CACHE_URL`, um endpoint por URL, usuário ACL nomeado, senha presente e endpoints e credenciais distintos. Encode os caracteres reservados dos componentes de credenciais. Informe `CLARUS_REDIS_CA_FILE` como caminho absoluto para um bundle legível. A inicialização carrega o bundle e fixa `CERT_REQUIRED` e `ssl_check_hostname=True` no Kombu e no backend de cache Django. As URLs aceitam identidade e endereço. Opções de URL e as variáveis `CELERY_BROKER_READ_URL`, `CELERY_BROKER_WRITE_URL` e `CELERY_RESULT_BACKEND` são rejeitadas no runtime de produção, pois o Celery pode resolvê-las na frente dos settings. O processo de migrations inicia com seus próprios requisitos de banco e sem clientes Redis.

O overlay local inicia Valkey com `port 0`, `tls-port 6379`, TLS 1.2/1.3 e autenticação de clientes pela ACL. A autoridade sintética emite certificados separados com SANs `broker` e `cache`. `default` vem desabilitado. O runtime de desenvolvimento mantém os seus settings, e o Compose histórico mantém o Redis descartável por meio de `deploy/local_settings.py`. O overlay P4 usa as mesmas validações TLS de produção.

| ACL | Escopo e comandos concedidos |
| --- | --- |
| `producer` | `~clarus:broker:*`. `PING`, identificação do cliente, `LPUSH`, `SADD`, `SMEMBERS`, `LLEN`, `MULTI`, `EXEC`, `DISCARD` |
| `worker` | Compartilha as permissões de publicação para indexação e retries. Usa `BRPOP`/`RPOP`/`RPUSH`, `SREM`, `WATCH`/`UNWATCH`, `HSET`/`HGET`/`HDEL`, `ZADD`/`ZREM`/`ZREVRANGEBYSCORE`, `SET`/`GET`/`DEL`/`EXISTS`/`PEXPIRE`, `EVALSHA`/`SCRIPT LOAD` e comandos Pub/Sub nos padrões do pidbox e eventos de worker |
| `throttle` | `~clarus:1:*`. `GET`, `SET`, `MGET`, `MSET`, `EXISTS`, `INCRBY`, `EXPIRE`, `DEL`, transações e identificação do cliente. Sem canais |
| Identidades de prova | Usuários descartáveis separados. Permitem `INFO`, `CONFIG GET`/`SET`, `ACL LOG`/`GETUSER` e inspeção de dados sintéticos para confirmar a configuração e induzir falhas |

Os padrões Pub/Sub são declarados literalmente em [prepare.py](../deploy/bk024-p4/prepare.py). A ACL do Valkey exige a autorização do padrão usado por `PSUBSCRIBE`. O primeiro smoke identificou as transações usadas pelo produtor e os padrões efetivamente solicitados pelo worker. A primeira rodada de SIGKILL identificou a negação de `RPUSH` na restauração. A nova rodada concedeu esse comando ao worker e comprovou a restauração. A liberação de um lock sintético confirmou a permissão de script Lua em uma chave do broker. A matriz valida a negação de `CONFIG GET` para todas as identidades de aplicação, o acesso cruzado por credencial e o uso de namespaces alheios. Utilize `ACL LOG` no ambiente descartável para identificar o comando e a identidade de qualquer nova negação.

## Execução local

Use o commit base como referência da imagem de uma árvore de trabalho candidata. Use um nome novo e guarde as saídas em diretório privado fora do projeto.

```bash
umask 077
project="clarus-bk024-p4-$(openssl rand -hex 5)"
evidence="$(mktemp -d /tmp/clarus-bk024-p4-evidence.XXXXXXXX)"
input="$(python3 deploy/bk024-p4/prepare.py)"
unset COMPOSE_PROFILES

docker build --build-arg VCS_REF="$(git rev-parse HEAD)" -t clarus:bk024-p4 .
compose() {
  docker compose --env-file "$input/compose.env" -p "$project" \
    -f compose.yaml -f compose.bk024-p4.yaml "$@"
}
probe() {
  compose run --rm -T --no-deps --user "$(id -u):$(id -g)" -e PYTHONPATH=/app \
    -v "$input/compose.env:/run/p4-probe.env:ro" \
    -v "$PWD/deploy/bk024-p4:/opt/p4:ro" api python /opt/p4/probes.py "$@"
}

compose up --no-build -d --wait postgres broker cache
compose run --rm -T migrate
compose run --rm -T grants
compose up --no-build -d --wait api worker
compose exec -T api python - < deploy/smoke.py > "$evidence/smoke.log" 2>&1
probe transport > "$evidence/transport.log" 2>&1
probe defaults > "$evidence/defaults.log" 2>&1
probe queue-state
```

Os probes com privilégios adicionais recebem o arquivo de credenciais por bind mount em contêineres temporários dedicados. Evite imprimir `compose config`, `docker inspect` com ambiente completo ou comandos de autenticação com senha. O smoke usa o substituto local de OpenAI e cobre upload, extração, indexação, busca com fonte esperada, Feedback, Analytics e revogação de credencial de integração.

Para injetar OOM, confirme a fila vazia e aguarde o término do smoke. O probe deixa os documentos da prova no PostgreSQL e restaura o limite em `finally`.

```bash
compose stop worker
probe broker-memory > "$evidence/broker-memory.log" 2>&1
compose start worker
# Use os dois IDs sintéticos registrados no log do probe.
probe verify-drained "$accepted_document" "$reprocessed_document"
probe cache-memory > "$evidence/cache-memory.log" 2>&1
compose stop cache
probe cache-down > "$evidence/cache-down.log" 2>&1
compose up --no-build -d --wait --no-deps cache
probe cache-restarted
bash deploy/bk024-p4/measure.sh "$project" "$input" "$evidence/timings"
```

Para o teste de certificado expirado, use um override temporário do comando do cache no mesmo projeto. O probe deve receber erro de TLS. Reaplique o Compose sem o terceiro arquivo para recuperar.

```bash
cat > "$evidence/expired.yaml" <<'YAML'
services:
  cache:
    command: [valkey-server, /run/valkey/valkey.conf, --maxmemory, 24mb,
              --appendonly, "yes", --appendfsync, always,
              --tls-cert-file, /run/valkey/expired.pem]
YAML
compose -f "$evidence/expired.yaml" up -d --no-build --no-deps cache
probe expired
compose up -d --no-build --wait --no-deps cache
```

## Evidências de falha e recuperação

| Ensaio | Resultado |
| --- | --- |
| Valkey, RESP e ACL | `INFO` e `CONFIG GET` confirmaram identidade, limites e `noeviction`. Readiness e smoke passaram com TLS e usuários distintos. Autenticação cruzada e comandos administrativos foram negados. |
| TLS | SAN correto e CA configurada passaram. CA desconhecida, certificado expirado, endereço IP sem SAN correspondente, senha inválida, usuário desabilitado e plaintext foram rejeitados. A CA desconhecida foi exercitada também pelo Kombu. Os testes de startup rejeitaram opções TLS inseguras e overrides de conexão. |
| Broker sob OOM | A publicação inicial retornou confirmação. Sob pressão o redis-py reportou `OutOfMemoryError`, envelopada por Kombu como `OperationalError` sem retry. Upload preservou o arquivo e respondeu 201 com publicação `unconfirmed`. `/process/` respondeu 503 com `task_publication_unconfirmed`. Arquivo e estado pendente ficaram no PostgreSQL. A fila manteve a entrega prévia enquanto o consumidor estava parado. |
| Janela de perda na reserva | O consumidor Kombu executou `BRPOP`. O Valkey rejeitou `ZADD` e `HSET` na transação de reserva e abortou `EXEC`. O ID saiu da fila e ficou ausente de `unacked` e de seu índice. A prova com o mesmo transporte reproduziu a perda sem TLS no Valkey e no Redis histórico. |
| Cache sob OOM | Leitura de uma chave existente passou, novas escritas falharam, o bucket já saturado negou a admissão e uma nova instituição recebeu erro antes de consumir IA. A API com throttle retornou 500. Trinta e dois incrementos concorrentes em Python retornaram valores únicos. O TTL expirou, e as instituições mantiveram chaves independentes. |
| Cache indisponível e recuperação | Leitura e escrita falharam durante a parada. O reinício no mesmo projeto reproduziu o contador e o TTL pelo AOF. Perda definitiva ou substituição do armazenamento de AOF ainda exige política de segurança e disponibilidade. |
| Broker indisponível e reconexão | Upload preservou o arquivo com publicação `unconfirmed`, e `/process/` retornou 503 com o estado pendente. A janela medida entre o início da sondagem de falha e o broker saudável foi de 6,19 s. O worker permaneceu em execução, reconectou e processou um documento novo em 0,215 s após o envio, com a fila vazia ao final. |

Os buckets BK-021 da cota institucional, Admin, Widget e DRF usam histórico de janela deslizante no cache. Get/set são operações separadas e a cota é aproximada em concorrência, conforme BK-021 SH-09. Na prova com cota de 1/h, 3 de 8 chamadas simultâneas da mesma instituição entraram. A chamada seguinte foi bloqueada e outra instituição manteve seu próprio bucket. A falha do backend propaga erro de admissão nas superfícies verificadas. A exceção de exposição previamente registrada é SH-12 no exchange de integração, onde autenticação inválida antecede o throttle e pode consumir consulta de banco. Ela não concede cota adicional a um cliente autenticado. O escopo e as taxas institucionais continuam definidos pelo contrato BK-021. [Relatório BK-021](bk-021-security-hardening-report.md)

### Perda na reserva sob OOM — bloqueante

No Kombu 5.6.2, `_brpop_read` recebe o item já removido da lista. O consumidor chama `QoS.append` antes do callback da tarefa. O pipeline envia `MULTI`, `ZADD unacked_index`, `HSET unacked` e `EXEC`. O registro em memória do consumidor ocorre depois de `EXEC` bem-sucedido. A retomada aplicou pressão apenas na entrada de `QoS.append`, depois do `BRPOP` real do Kombu, e executou o pipeline original. O limite de 1 byte serviu para reproduzir a falha de forma determinística. `INFO commandstats` registrou uma rejeição para cada gravação e uma falha de `EXEC` por serviço. O redis-py reportou `OutOfMemoryError` no primeiro comando da fila do pipeline, `ZADD`. O callback da tarefa ficou sem execução. [Transporte Redis no Kombu 5.6.2](https://github.com/celery/kombu/blob/v5.6.2/kombu/transport/redis.py)

| Controle descartável | Reserva sob OOM | Depois de aliviar a pressão e reiniciar |
| --- | --- | --- |
| Valkey 8.1.13 com TLS e ACL do P4 | O produtor HTTP confirmou a publicação. A lista, o hash e o índice ficaram sem o ID depois da falha. O documento seguiu PENDING, na geração 0 e tentativa 0. | Um consumidor novo sondou a restauração com visibilidade 0 e encontrou a fila vazia. Após reinício do broker com AOF e `appendfsync always`, uma mensagem de controle em outra fila persistiu e o ID original continuou ausente. |
| Valkey 8.1.13 sem TLS, com as mesmas ACLs do consumidor | O transporte reproduziu a mesma retirada e as mesmas rejeições. | O consumidor novo e o reinício com AOF preservaram só a mensagem de controle. |
| Redis 7.4.11 sem TLS, com as mesmas ACLs do consumidor | O transporte reproduziu a mesma retirada e as mesmas rejeições. | O consumidor novo e o reinício com AOF preservaram só a mensagem de controle. |

O transporte desta versão separa remoção e registro de entrega. O AOF reexecuta as operações efetivadas, incluindo a retirada da lista. A sondagem com visibilidade 0 mostra que encurtar o timeout não recupera uma reserva ausente dos índices. O retry da aplicação pertence a uma tarefa que já começou e a lógica de publicação pertence ao produtor. Essas duas etapas ficam fora da falha de reserva. A concessão de `RPUSH` observada no SIGKILL permite restaurar uma reserva existente. [Persistência do Valkey](https://valkey.io/topics/persistence/)

**Recuperação operativa verificada.** Depois de aliviar a pressão, examine documento, arquivo, geração, tentativa e horário da última alteração no PostgreSQL. Correlacione `task.published` com eventos de processamento e examine fila e índices de entrega. Um documento PENDING isolado é sinal para investigação, pois também pode existir backlog ou falha anterior à publicação. Para o documento autorizado e confirmado como parado, solicite `POST /process/` e confira `202` com `X-Clarus-Task-Publication: published`. A operação cria uma nova geração e um novo ID. No ensaio, uma entrega duplicada da geração 0 foi publicada junto com a geração 1. O worker classificou a geração antiga como obsoleta e terminou com READY, um chunk válido, tentativa 1 e fila de trabalho drenada. O PostgreSQL contém o necessário para reprocessar o documento, mas carece de um registro durável do ID da entrega original, de confirmação do broker e de uma visão transacional da fila.

| Alternativa | Avaliação |
| --- | --- |
| Recolocar no consumidor ao capturar o erro | `LPUSH` também recebe OOM sob a mesma pressão. Esperar em memória por espaço deixaria a única cópia no processo durante o erro. |
| Limite e margem de memória | Reduz a probabilidade de atingir OOM. O limite isolado e a fila de publicação atual carecem de uma reserva atômica de capacidade para as gravações de QoS. |
| Reserva atômica no transporte | No controle Valkey, `BLMOVE` recebeu OOM e preservou o item na origem. Depois de aliviar a pressão, moveu o mesmo item para a lista de processamento. Uma adoção exige testar também clientes já bloqueados, recuperação de in-flight, acknowledgements, prioridade e compatibilidade com o ciclo Celery. Streams ou outro transporte que retenha entregas exigem validação equivalente. [BLMOVE](https://valkey.io/commands/blmove/) · [Grupos de consumidores Valkey](https://valkey.io/commands/xreadgroup/) |
| Reconciliação durável baseada no PostgreSQL | É a opção inicial a avaliar para o requisito documental. Precisa registrar a intenção e a identidade da geração de forma durável, distinguir backlog de falha e coordenar publicação, progresso e fencing. Converter a triagem manual em republicação automática de PENDING requer decisão adicional sobre estado e idempotência. |

A remediação de runtime continua pendente de decisão técnica. O procedimento existente por `/process/` foi validado como recuperação manual de um documento conhecido. A matriz não fecha o requisito de recuperação automática de uma mensagem aceita. Para a revisão, o oráculo de aceite é observar a mesma entrega preservada ou uma reconciliação durável comprovada depois da falha real de reserva, com estado PostgreSQL correto e ausência de duplicação persistente.

`X-Clarus-Task-Publication` registra o resultado conhecido pelo produtor, com valores `published`, `unconfirmed` e `deferred`. O estado `deferred` ocorre quando uma transação externa ainda controla o callback. HTTP 201 confirma o upload e mantém o arquivo recuperável por `/process/`. HTTP 503 com `task_publication_unconfirmed` pode ocorrer depois do commit. Uma falha de conexão pode ocultar uma entrega que ocorreu. Antes de reprocessar examine o estado, a geração e a telemetria. A geração muda na republicação manual e invalida callbacks antigos. A tentativa cerca o processamento concorrente da mesma geração. A publicação inicial ou de indexação ocorre em callback pós-commit, com a janela de falha já prevista pelo BK-023. READY sem chunks requer recuperação por reindexação ou reprocessamento, conforme a causa. [Contrato de jobs](architecture/jobs.md)

O produtor e os workers preservam a telemetria BK-022. Para esta matriz, correlacione `task.published`, `task.publish_failed`, eventos de ciclo de tarefa e de processamento/indexação com geração e tentativa. A sondagem de prontidão do broker confirma conexão, inclusive quando uma publicação posterior pode falhar por OOM. Para memória e filas, consulte `INFO memory`, `INFO errorstats`, profundidade da fila e índices de `unacked` usando uma identidade operacional própria. Retenha contagens, timestamps e resultados de autorização. Os logs da aplicação filtram URLs, payloads e mensagens de erro de bibliotecas. Falhas de conexão podem aparecer como evento genérico de Celery. Na retomada, a busca pelos valores do token HTTP e das credenciais ACL sintéticas no log consolidado da matriz encontrou zero ocorrências. O ensaio mede recuperação por estado do PostgreSQL e do broker e conserva os logs de shutdown fora do repositório. [Runbook de observabilidade](bk-022-observability-runbook.md)

## Celery e limites

| Parâmetro | Valor de runtime |
| --- | --- |
| `task_acks_late` / `task_reject_on_worker_lost` | `True` / `None` (default efetivamente falso) |
| `worker_prefetch_multiplier` / concorrência do Compose | 1 / 2, prefork |
| `visibility_timeout` | 3.600 s, default do Kombu. Em `measure.sh`, 20 s exclusivamente para o ensaio |
| `worker_soft_shutdown_timeout` / cancelamento em perda de conexão | 0 / desabilitado |
| `task_soft_time_limit` / `task_time_limit` | Ausentes |
| I/O BK-023 | TCP 4 s, socket 5 s, `BRPOP` de 1 s, retry de conexão no startup e após perda, até 100 tentativas do worker |
| Retry de publicação | Habilitado, máximo de 3 retries, com intervalos iniciais 0/0,2/0,4 s |
| Retry de tarefa | Exceções transitórias tipadas, backoff exponencial, jitter, máximo de 3 retries e teto configurado de 300 s |
| Grace period local | 165 s do Compose histórico |

Tarefas registradas são `config.tasks.ping`, extração de documento e indexação. A aplicação não configura Celery Beat, tarefas de negócio periódicas ou ETA próprio. O autoretry do Celery pode usar countdown. Indexação envia lotes de até 96 entradas ao provider com timeout de 30 s por chamada e sem retry do SDK. O caso de 1.200 chunks exige até 13 chamadas sequenciais. Isso permite que uma cauda de processamento real ultrapasse uma janela de desligamento de 120 s, mesmo quando cada chamada respeita seu próprio timeout.

O C-1 do BK-023 observou cerca de 106 s até a reentrega com 20 s de visibilidade. O valor controla a elegibilidade de redelivery; a varredura de restauração e a disponibilidade do worker acrescentam atraso. A janela de 120 s da futura opção Fargate se refere ao encerramento do contêiner. Soft shutdown do Celery pertence à transição para cold shutdown e requer configuração de sinal e tempo coerentes. [Configuração Celery 5.6](https://docs.celeryq.dev/en/v5.6.3/userguide/configuration.html) · [Parâmetros de Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters.html)

### Tempos locais observados

Dois processos prefork consumiram as tarefas. O caso médio executou enquanto o longo aguardava o provider sintético. Os tempos de fila abaixo são até o início da extração segundo `task.started`. As durações de execução vieram dos eventos de estágio e o total inclui a verificação de chunks persistidos.

| Caso | Chunks finais | Fila inicial | Extração / indexação | Total após envio |
| --- | ---: | ---: | ---: | ---: |
| Pequeno, após iniciar o worker | 1 | 1,298 s | 0,051 s / 0,014 s | 1,426 s |
| Médio | 64 | 0,022 s | 0,069 s / 0,052 s | 0,273 s |
| Longo, incluindo 5 s de atraso sintético | 1.200 | 0,002 s | 0,366 s / 5,653 s | 6,371 s |
| Retry de indexação | 1 | 0,002 s | 0,014 s / 0,011 s seguida de 0,013 s | 0,201 s |
| SIGTERM durante indexação | 16 | 0,002 s | 0,018 s / 4,291 s, incluindo espera controlada | 4,469 s |
| SIGKILL durante indexação | 1.200 | 1,339 s | 0,366 s / 0,844 s na execução que concluiu | 99,888 s |

- **SIGTERM**. O worker encerrou em 6,93 s, com saída 0, uma execução de indexação e entrega confirmada. O broker terminou sem mensagens pendentes. A espera de quatro segundos no provider foi controlada pelo ensaio.
- **SIGKILL**. Saída 137 em 0,28 s. O broker preservou a entrega sem ack, com o mesmo ID após reiniciar o worker. O ID voltou à execução com `redelivered=true` em 94,59 s a partir do envio do sinal, mesmo com visibilidade de 20 s. Houve duas execuções de indexação, com contador de retry 0 em ambas. A execução de retomada levou 0,844 s. O job documental refletido no PostgreSQL permaneceu na tentativa de extração 1 e terminou READY com 1.200 chunks, embeddings de 1.536 dimensões e posições únicas. Fila e livros de entregas ficaram vazios.
- **Retry e fencing**. A falha transitória de embedding republicou o mesmo ID com contador de retry 1. No PostgreSQL real, o lock da linha serializou a alocação de tentativas e as trocas do conjunto de chunks. Os casos sistêmicos de obsolescência exercitam retomada após mudança de geração/tentativa. Duas indexações com a mesma identidade ainda podem executar o provider e trocar o conjunto em sequência. A restrição de posição e a transação impedem duplicação persistente, enquanto a última escrita ainda pode substituir o resultado da primeira. O smoke confirmou a fonte recuperada no Chat.

Os limites atuais foram mantidos. Os testes sintéticos medem a mecânica de shutdown e reentrega. Um limite de produção exige medir latência de provider e parsing na cauda, reservar tempo para restauração e definir o objetivo de recuperação. Se a classe longa exceder a janela, avaliar indexação em etapas duráveis de lote com consolidação cercada por geração/tentativa. A aprovação dessa alternativa e de qualquer mudança de modelo fica condicionada a medições representativas e à decisão sobre durabilidade da fila.

## Sucessão de contrato e regressões

`clarus.capture-source/bk-024/3` é candidato. O manifesto [bk024_capture_v3.json](../backend/tests/fixtures/bk024_capture_v3.json) protege a closure de 55 raízes e 196 arquivos, com 70 referências dinâmicas, incluindo settings de produção, Compose P4, configuração Valkey, parâmetros dos clientes e preparação do fixture local. SHA-256 `dd9191c9a986e4a3c8a3d7e41f94b589c67400951cf09d492d21fb0a6f3be23d`.

`BK024_V2_BASELINE` aponta para `8845d4faa08db77a64280ed2dbd7dba5efa1be69`. O verificador lê os arquivos congelados do Git e confere o digest do manifesto `/2` `8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97`. BK-020 a BK-024/2 continuam verificáveis historicamente. `PYTHONPATH=backend python -m tests.verify_bk022_sources --current bk024` verifica o candidato.

O detector P3-N04 combina análise estrutural com fallback para literais importáveis de `apps` e `config`. A matriz altera o chamador, recalcula seu hash e exercita aliases de `include`, handlers em string, settings Django com imports, `getattr(importlib, "import_module")`, mutações de DRF, autodiscovery e um registro desconhecido contendo um alvo local. As exclusões de comparação de identidade dos settings de teste/avaliação estão declaradas no detector. Imports produzidos exclusivamente em runtime por dados externos continuam sujeitos à revisão da closure.

| Suíte | Resultado |
| --- | --- |
| D38, D29, segurança BK-021, jobs, concorrência, contratos e observabilidade tocados | 510 passaram, 1 integração fora da seleção padrão |
| R1 | 144 testes Python de contrato/regressão, verificador de fontes e 224 JS com Node 24.14.0 |
| R2 | 209 passaram em PostgreSQL descartável |
| R3 | 43 sistêmicos e 4 de integração histórica passaram, com retorno 0 e verificação de limpeza aprovada. O executor e os subprocessos usaram os pins. |
| P1 | Harness completo, incluindo oito testes de roles, conversão legada, verificadores de drift e smoke |
| P2 | Referência PostgreSQL 18.7/pgvector 0.8.6 recompilada, identidade, grants, consultas e smoke verificados |

R1, R2, R3, P1, P2, testes direcionados, smoke, SIGTERM/SIGKILL, TLS/ACL e cache vieram dos resultados preservados da primeira execução. Na retomada foram feitos os controles de reserva com o Kombu efetivo, os reinícios com AOF, a reconciliação manual, a verificação de fontes e as checagens de lint e formato. O histórico do R3 inclui uma rodada interrompida, uma rodada com resíduo de bindings sob versões diferentes nos subprocessos e uma rodada com ambiente Python incompleto. A referência é a rodada final de retorno 0. R4, R5, migração de transporte, reconciliação automática, testes de cauda com provider real e failover de infraestrutura permanecem fora dos resultados.

## Findings herdados

- P1 F-02, N-01 e N-02 seguem para P6. P1 F-03 permanece para novas tabelas. P1 F-04 cobre a role legada.
- P2 F-01 mantém o gate de segurança do pgvector. P2 F-02 mantém a diferença de agregação vetorial. P2 N-01/N-02/N-03 permanecem para documentação e housekeeping.
- P3 N-02 permanece para a mensagem não fatal do Gunicorn. P3 N-03 permanece para a normalização de `/health%2F`. P3 N-04 tem cobertura no candidato `/3`.

## Limpeza e condições para implantação

Preserve as evidências fora da árvore e valide a propriedade dos contêineres, redes e volumes pelo label `com.docker.compose.project`. Compare com os IDs anotados na criação antes de remover. Em seguida execute `compose down --volumes` apenas com o nome da rodada descartável. Confirme que os filtros de label retornam zero recursos. O bind de AOF e os certificados ficam em `$input`; remova apenas esse diretório privado criado por `prepare.py` depois de preservar a evidência necessária. Arquivos de credenciais e chaves ficam fora do relatório. Mantenha os projetos e volumes anteriores.

Antes de implantar, a revisão independente precisa repetir a matriz, decidir sobre a perda no par `BRPOP`/registro de entrega e o intervalo PostgreSQL/publicação, fixar durabilidade e recuperação dos dois serviços e aprovar uma política de shutdown e limites para a cauda real. O congelamento do `/3` exige decisão, commits locais aprovados e verificação no HEAD final.
