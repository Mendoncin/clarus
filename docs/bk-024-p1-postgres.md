# BK-024 Fase 2 P1 — Roles e privilégios PostgreSQL

O Compose local separa o bootstrap, as migrations e o runtime. Em um volume
novo, o PostgreSQL cria as roles e instala `vector`. O operador aciona
`migrate` e depois `grants`, ambos como `clarus_owner` e no perfil `ops`.
`up api worker` inicia o runtime como `clarus_app` e suas dependências de
PostgreSQL e Redis. Em banco novo, a liveness HTTP pode passar enquanto a
readiness termina com erro e informa `migrations: pending_migrations`.
Conclua os dois comandos explícitos antes de encaminhar trabalho ao runtime.
As credenciais do Compose são sintéticas e os comandos usam
`--env-file /dev/null`. [Perfis no Docker Compose](https://docs.docker.com/compose/how-tos/profiles/)

## Operação local

### Migrations posteriores e revalidação

Antes de qualquer migration que crie tabelas, verifique cada tabela nova
contra a política de grants. Revise a lista de tabelas e colunas se uma
migration mudar os acessos de runtime. Execute os serviços em série no
projeto Compose que contém o volume a atualizar. [Política de grants](../deploy/postgres/grants.sql)

```bash
docker compose --env-file /dev/null stop api worker
docker compose --env-file /dev/null up -d --wait postgres redis
docker compose --env-file /dev/null run --rm migrate
docker compose --env-file /dev/null run --rm grants
docker compose --env-file /dev/null run --rm grants \
  --set=verify_only=1 --file=/opt/clarus-postgres/grants.sql
docker compose --env-file /dev/null up --no-build -d --wait api worker
docker compose --env-file /dev/null exec -T api python manage.py readiness
```

O verificador roda em uma transação e consulta os privilégios efetivos.
`verify_only` preserva as ACLs. O modo de aplicação reconcilia ACLs de tabelas,
colunas, sequências e rotinas de trigger. Ownership incorreto, memberships
inesperadas e privilégios administrativos interrompem a execução. Corrija
ownership e memberships na etapa administrativa, após identificar a origem.
O bootstrap normal também pode ser reaplicado no socket local com
`docker compose --env-file /dev/null exec -T postgres sh /opt/clarus-postgres/bootstrap.sh`.

### Converter um volume da Fase 1

Use o nome original do projeto para manter o vínculo com o volume. Faça
o [backup do banco local](#backup-e-restauração-em-volume-novo) e drene
API e worker antes da conversão. O procedimento
foi testado para o cluster dedicado da Fase 1, iniciado com `clarus_local`
como superusuário. Mantenha o dump em destino local protegido enquanto durar a
janela de reversão.

```bash
docker compose --env-file /dev/null stop api worker
docker compose --env-file /dev/null up -d --wait postgres
docker compose --env-file /dev/null exec -T postgres sh /opt/clarus-postgres/bootstrap.sh --legacy
```

Em seguida, siga a sequência de migrations e revalidação. A conversão legada
usa o socket do contêiner, cria `clarus_admin` e transfere banco, schema, tabelas,
sequências e funções de trigger de domínio na mesma transação. A role antiga
fica sem login e sem senha. A extensão legada permanece sob essa role
administrativa desativada. Em reexecuções administrativas após a conversão,
use `bootstrap.sh` sem argumentos. O bootstrap exige um cluster local dedicado
com os bancos padrão e `clarus_local`.

### Backup e restauração em volume novo

A origem é o banco `clarus_local` do projeto que contém o volume original.
Use `clarus_local` como role de backup antes da conversão da Fase 1. Num
volume convertido ou provisionado pelo P1, use `clarus_admin`.
Salve os dois blocos abaixo no mesmo script Bash e execute-o a partir da raiz
do repositório, ou reúna-os num subshell `( ... )`. Assim, `set -e` e `exit 1`
encerram somente o procedimento em caso de falha. Ajuste `source_project` ao
nome real do projeto de origem e informe `CLARUS_RESTORE_PORT` com uma porta
TCP livre em 127.0.0.1 (por exemplo, `CLARUS_RESTORE_PORT=18201 bash restore.sh`).

```bash
set -euo pipefail
umask 077
: "${CLARUS_RESTORE_PORT:?Informe uma porta loopback livre para o destino}"
python3 - "$CLARUS_RESTORE_PORT" <<'PORT'
import socket
import sys

port = int(sys.argv[1])
if not 1024 <= port <= 65535:
    raise SystemExit("Porta de restore fora do intervalo 1024–65535")
with socket.socket() as sock:
    sock.bind(("127.0.0.1", port))
PORT
source_project=clarus-bk024-local
source_admin=clarus_local
backup_dir="$(mktemp -d)"
dump="$backup_dir/clarus_local.dump"

source_compose() { docker compose --env-file /dev/null -p "$source_project" "$@"; }
docker volume inspect "${source_project}_postgres" >/dev/null
source_compose stop api worker
source_compose up -d --wait postgres
source_compose exec -T postgres pg_dump -Fc --no-password \
  -U "$source_admin" -d clarus_local > "$dump"
source_compose exec -T postgres pg_restore --list < "$dump" > "$backup_dir/archive.toc"
sha256sum "$dump" > "$backup_dir/archive.sha256"
counts_sql='SELECT (SELECT count(*) FROM public.django_migrations),
                   (SELECT count(*) FROM public.institutions_institution),
                   (SELECT count(*) FROM public.documents_document),
                   (SELECT count(*) FROM public.documents_chunk);'
source_compose exec -T postgres psql -XAtq -v ON_ERROR_STOP=1 --no-password \
  -U "$source_admin" -d clarus_local -c "$counts_sql" > "$backup_dir/source.counts"
printf 'Backup em %s\n' "$backup_dir"
```

Mantenha os demais escritores suspensos até concluir o dump e registrar as
contagens, para que ambas as verificações usem o mesmo estado da origem.

O destino é outro projeto Compose com volume novo. O bootstrap cria o banco,
as roles e a extensão antes da restauração. Use a imagem Clarus da mesma
revisão da origem. Restaure apenas arquivos de origem confiável. O dump
contém um banco, e roles, memberships, configurações do cluster e arquivos de
mídia exigem recuperação própria. Preserve também o volume de mídia se
precisar restaurar os arquivos enviados. [Documentação de pg_dump](https://www.postgresql.org/docs/18/app-pgdump.html)

```bash
target_project="clarus-bk024-restore-$(date -u +%Y%m%d%H%M%S)-$$"
test "$source_project" != "$target_project"
if docker volume inspect "${target_project}_postgres" >/dev/null 2>&1; then
  printf 'O volume de destino já existe.\n' >&2
  exit 1
fi
target_compose() { docker compose --env-file /dev/null -p "$target_project" "$@"; }
sha256sum --check --status "$backup_dir/archive.sha256"
target_compose up -d --wait postgres redis
target_sql() {
  target_compose exec -T postgres psql -XAtq -v ON_ERROR_STOP=1 --no-password \
    -U clarus_admin -d clarus_local -c "$1"
}
test "$(target_sql "SELECT to_regclass('public.django_migrations') IS NULL")" = t
target_compose exec -T postgres pg_restore --no-password -U clarus_admin \
  -d clarus_local --role=clarus_owner --no-owner --no-acl --no-comments \
  --single-transaction < "$dump"

target_sql "$counts_sql" > "$backup_dir/target.counts"
cmp "$backup_dir/source.counts" "$backup_dir/target.counts"
target_compose run --rm migrate python manage.py migrate --check
target_compose run --rm grants
target_compose run --rm grants --set=verify_only=1 --file=/opt/clarus-postgres/grants.sql
CLARUS_LOCAL_PORT="$CLARUS_RESTORE_PORT" target_compose up --no-build -d --wait api worker
target_compose exec -T api python manage.py readiness
```

Se outra aplicação ocupar a porta entre a checagem e a publicação, a subida
falhará. Preserve o destino restaurado, selecione outra porta explicitamente
e retome apenas a subida e as verificações finais.

O `pg_restore` executa a restauração em uma transação sob `clarus_owner`,
preserva o ownership administrativo do pgvector provisionado no destino e
recria o domínio com o owner local. Os comentários e as ACLs do arquivo
ficam fora da restauração. O serviço `grants` reaplica e verifica a política
P1, inclusive quando a origem era um volume da Fase 1. A liveness e a
readiness validam a operação do runtime. As contagens comparam o histórico
de migrations e os registros das tabelas selecionadas. Confira também
registros de referência e os arquivos de mídia recuperados antes de usar
o destino. [Documentação de pg_restore](https://www.postgresql.org/docs/18/app-pgrestore.html)

### Executar a validação descartável

Com a imagem local já construída, execute
[deploy/postgres/test.sh](../deploy/postgres/test.sh). Use
`CLARUS_LOCAL_IMAGE` se a tag diferir da padrão. O script cria dois projetos
Compose com nomes próprios, porta HTTP loopback efêmera, banco sem porta
publicada e volumes separados. As mutações de teste usam as credenciais
sintéticas desses projetos e os volumes são removidos no final.

```bash
bash deploy/postgres/test.sh
```

## Matriz D30 e D30b

| Item | Configuração e verificação |
| --- | --- |
| D30 — Bootstrap | `clarus_admin` é o superusuário da imagem local e cria a extensão, configura os bancos e transfere a propriedade. O Compose fornece sua credencial ao serviço PostgreSQL. |
| D30 — Migrations e grants | `clarus_owner` é LOGIN, NOINHERIT, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOREPLICATION e NOBYPASSRLS. É proprietário de `clarus_local`, `public` e dos objetos de domínio. `migrate` e `grants` usam essa identidade em serviços distintos. |
| D30 — Runtime | `clarus_app` tem os mesmos atributos restritos do owner, `CONNECT` em `clarus_local` e `USAGE` em `public`. Tem zero memberships, opção de grant ou privilégios de DDL nos objetos de domínio. `TEMPORARY`, `CREATE` no banco e schema, `TRUNCATE`, `REFERENCES`, `TRIGGER` e `MAINTAIN` ficam fora dos grants. O bootstrap remove o acesso via `PUBLIC` aos bancos de manutenção desse cluster. |
| D30b — Objetos existentes | A lista de tabelas e colunas determina os grants. Sequências `SERIAL` vinculadas ao default de uma coluna de tabela com `INSERT` recebem apenas `USAGE`. Com o schema atual, as colunas geradas por `IDENTITY` funcionam sem ACL de sequência. |
| D30b — Objetos futuros | `ALTER DEFAULT PRIVILEGES FOR ROLE clarus_owner` remove grants de tabelas e sequências para `PUBLIC` e runtime tanto globalmente quanto em `public`. Rotinas futuras do owner começam com execução privada. Uma alteração que exponha novos objetos atualiza a lista revisada e roda `grants` após `migrate`. Um novo `SERIAL` em tabela de escrita já autorizada recebe o grant necessário na reconciliação. |
| D30b — Funções e ownership | A verificação distingue relações e rotinas de domínio, objetos internos de catálogo e membros da extensão. Em funções de trigger existentes de domínio, o runtime perde o `EXECUTE` direto. Os triggers continuam disparando sob as regras PostgreSQL e os testes exercitam as validações em DML. Funções, tipos e operadores do pgvector preservam seus privilégios. |

Os defaults por schema são aditivos aos defaults globais. A política trata
os dois níveis e mantém objetos novos privados até revisar seu uso. As
permissões normais de leitura dos catálogos e o acesso necessário ao pgvector
seguem a semântica do PostgreSQL. [Documentação de ALTER DEFAULT PRIVILEGES](https://www.postgresql.org/docs/18/sql-alterdefaultprivileges.html)
· [Documentação de CREATE TRIGGER](https://www.postgresql.org/docs/18/sql-createtrigger.html)

## Inventário dos grants existentes

Os nomes são de tabelas do schema `public`. Os grants referem-se a
`clarus_app`.

| Grants de tabela | Tabelas |
| --- | --- |
| SELECT, INSERT, UPDATE, DELETE | `accounts_user`, `assistants_assistant`, `auth_group`, `django_session`, `documents_document` |
| SELECT, INSERT, DELETE | `accounts_user_groups`, `accounts_user_user_permissions`, `auth_group_permissions`, `authtoken_token`, `conversations_knowledgegapmark`, `django_admin_log`, `documents_chunk`, `documents_documentfile` |
| SELECT, INSERT, UPDATE | `conversations_feedback`, `institutions_institution` |
| SELECT, INSERT | `conversations_conversation`, `conversations_knowledgegapcaptureinterval`, `conversations_knowledgegapcoveragefailure`, `conversations_knowledgegapretentionscope`, `conversations_message`, `conversations_widgetsession`, `institutions_analyticscohortrelease`, `institutions_analyticscohortsnapshot`, `integrations_integration`, `integrations_integrationcredential`, `integrations_integrationsession` |
| SELECT | `auth_permission`, `conversations_knowledgegapcaptureepoch`, `django_content_type`, `django_migrations`, `institutions_analyticsmonthlypublication`, `institutions_analyticsprivacyrelease` |

| Grants de coluna | Colunas |
| --- | --- |
| UPDATE em `conversations_conversation` | `updated_at` |
| UPDATE em `conversations_knowledgegapcaptureinterval` | `ended_at`, `certified`, `retention_checked_at` |
| UPDATE em `conversations_knowledgegapretentionscope` | `deadline`, `prepared_at` |
| UPDATE em `institutions_analyticscohortsnapshot` | `published_at` |
| UPDATE em `integrations_integration` | `name`, `is_active`, `allowed_origins`, `updated_at` |
| UPDATE em `integrations_integrationcredential` e `integrations_integrationsession` | `revoked_at` |

## Contratos BK-019

| Tabela ou contrato | Permissões e evidência no código |
| --- | --- |
| `institutions_analyticsprivacyrelease` e `institutions_analyticscohortrelease` | Ledgers de release com triggers de UPDATE, DELETE e TRUNCATE da migration de instituições `0005`. V4 ficou somente leitura após D-N1(a) em `monthly.publish_month` e `privacy_accounting.reserve_release`. V5 conserva INSERT para `cohort_reporting`. |
| `institutions_analyticsmonthlypublication` | Snapshots v4 históricos, somente leitura após D-N1(a). |
| `institutions_analyticscohortsnapshot` | V5 insere na publicação e na recuperação. `ledger_integrity.recover_snapshot` restaura o `published_at` original após inserir o snapshot recuperado. UPDATE só nessa coluna e DELETE reservado ao owner. |
| `conversations_knowledgegapcaptureinterval` | A migration de conversas `0008` permite fechar intervalos e avançar o relógio sob condições. `knowledge_gap_coverage.record_transition` fecha e certifica o anterior. `observe_operational_time` avança o relógio. DELETE é retirado e UPDATE fica nessas três colunas. |
| `conversations_knowledgegapretentionscope` | As migrations `0010` e `0013` protegem o prazo e a preparação. `mark_deadline` encurta o prazo. `prepare_cohort_retention` grava `prepared_at`. DELETE é retirado e UPDATE fica nas duas colunas. |
| `conversations_knowledgegapmark` | As migrations `0010`, `0013` e `0014` protegem escopo, categoria e truncamento. O runtime captura por INSERT e mantém DELETE para o expurgo obrigatório de `monthly.cleanup_scope`, que registra a perda de cobertura na mesma transação. UPDATE é retirado. |
| `conversations_knowledgegapcoveragefailure` e `conversations_knowledgegapcaptureepoch` | O primeiro registra falhas por INSERT na captura e no expurgo. O epoch é inicializado pelas migrations e lido no runtime. |
| `conversations_conversation` e `conversations_message` | A migration `0017` conserva os triggers de UUID público. A conversa contém estado atualizado por turns. Mensagens são inseridas e lidas. |

A separação é por identidade de banco. O P1 mantém a mesma role para os
comandos de domínio que precisam executar as escritas listadas acima. A
aplicação continua responsável por autorizar preparação, recuperação e
publicação. Os grants restritos por coluna preservam esses fluxos e os checks
existentes de integridade.

## Evidências da implementação

A validação local usou Docker rootless, PostgreSQL 18.6 e pgvector 0.8.7.
No banco novo, o catálogo registrou 55 migrations aplicadas, 32 tabelas,
112 índices, 29 sequências e 7 rotinas de trigger de domínio sob a propriedade
de `clarus_owner`. Nenhuma sequência do schema atual precisava de grant para
`clarus_app`.

| Verificação | Resultado local |
| --- | --- |
| Harness PostgreSQL | 8 testes, com 65 verificações negativas, incluindo a migration Django com DDL. Sessões reais de `clarus_app` receberam SQLSTATE `42501` nos testes SQL de administração, alteração de evidência, escalada, filesystem e replicação. A conexão a `postgres` confirmou recusa por privilégio no handshake. |
| Regras de integridade | O INSERT de uma release v5 e os ajustes legítimos de snapshot, relógio e prazo funcionaram. Dois ajustes inválidos receberam `23514`, mesmo sem `EXECUTE` direto do runtime sobre as funções de trigger. O expurgo de uma marca expirada registrou a perda de cobertura. |
| Idempotência e defaults | O bootstrap administrativo foi reaplicado. A reaplicação dos grants preservou a política. Tabela, rotina e sequência novas sem aprovação ficaram privadas. Um novo `SERIAL` em tabela autorizada recebeu `USAGE` após reconciliação e rejeitou `setval`. |
| Drift | O modo de verificação recusou ownership divergente, grant por coluna indevido em `django_migrations`, membership com `SET TRUE`, falta do grant de sequência necessário e grant global indevido para tabelas futuras. |
| Volume Fase 1 | O cluster conservou o mesmo identificador e dado sintético preexistente após a conversão. `migrate` como owner confirmou o histórico aplicado e `clarus_app` leu o registro existente. |
| Smoke Compose | Saúde HTTP e readiness, API e worker como `clarus_app`, upload TXT, processamento via broker até READY, chunk com embedding de 1.536 dimensões, retrieval com fonte, criação e edição de Feedback, resumo institucional, Analytics e revogação de credencial e sessão de integração. |
| R1 e fontes | 94 testes Python, 224 testes JavaScript e verificação da versão `clarus.capture-source/bk-024/1` passaram. |
| R2 e R3 | R2 passou com 209 testes. R3 passou com 43 sistêmicos e 4 integrações históricas. As rodadas finais usaram Kombu 5.6.2 e Redis Python 6.4.0. As tentativas iniciais de R3 precisaram de ajustes no contexto Docker e no ambiente Python dos subprocessos. |
| Regressões direcionadas | 657 testes passaram, incluindo BK-021, contratos HTTP/OpenAPI, observabilidade e regressões de ledger e retenção. |

Todos os bancos usados em testes eram descartáveis e isolados. A árvore
começou limpa na branch `feat/bk-024-deploy-infrastructure` e terminou com
alterações locais. O HEAD permaneceu no baseline, sem commits. A configuração
`.env` real ficou fora da execução.

- Alterados [README.md](../README.md), [compose.yaml](../compose.yaml) e [deploy/smoke.py](../deploy/smoke.py).
- Criados [bootstrap.sh](../deploy/postgres/bootstrap.sh), [bootstrap.sql](../deploy/postgres/bootstrap.sql), [defaults.sql](../deploy/postgres/defaults.sql), [grants.sql](../deploy/postgres/grants.sql) e [10-clarus.sh](../deploy/postgres/initdb/10-clarus.sh).
- Criados [test.sh](../deploy/postgres/test.sh), [test_roles.py](../deploy/postgres/test_roles.py) e este relatório.

## Remediação pós-revisão

| Finding | Evidência local |
| --- | --- |
| F-01 | Com `ops` desativado, `up api worker` deixou zero migrations aplicadas e zero contêineres de `migrate` e `grants`. Os dumps de schema antes e depois foram idênticos. A readiness confirmou PostgreSQL disponível, informou `migrations: pending_migrations` e saiu com código 1. Na sequência explícita, o recorder mostrou 55 migrations e ownership de `clarus_owner`. O runtime obteve acesso ao recorder após o comando `grants`. A readiness e o smoke passaram com `clarus_app` na API e no worker. |
| F-05 | Dois dumps sintéticos, um anterior à conversão e outro posterior, foram restaurados em volumes novos distintos. O histórico de migrations, as contagens e o registro de referência coincidiram. A reaplicação e a verificação de grants passaram nos dois destinos, e a readiness passou no destino do dump convertido. |

O harness PostgreSQL reaplicou os testes de permissões, drift e conversão.
Passaram os 8 testes do harness, 99 testes direcionados e 1 integração de
eventos com Redis e worker real. As regressões cobriram liveness, readiness,
HTTP, `clarus.events/1` e a captura `bk-024/1`. A remediação alterou apenas a
orquestração Compose, o harness e a documentação. A validação desta rodada
usou o smoke real e regressões direcionadas, com os resultados integrais
anteriores de R2 e R3 registrados acima.

| Finding residual | Encaminhamento |
| --- | --- |
| F-02 | A aplicação de grants repara drift sem detecção prévia. Encaminhado ao P6. |
| F-03 | É obrigatória a verificação de novas tabelas contra a política de grants antes de qualquer migration que as crie. |
| F-04 | A remoção da role legada em volume convertido exige procedimento controlado posterior. |

## Limites da implantação

O bootstrap usa superusuário em um cluster PostgreSQL local dedicado. Uma
implantação gerenciada deve adaptar a criação de `vector` e o provisionamento
de banco e schema aos privilégios do serviço. O admin gerenciado pode ter
permissões diferentes de um superusuário PostgreSQL. Atualizações e remoção
da extensão são operações administrativas, inclusive uma reversão que
alcance `documents.0005_vector_extension`. Para uma migration futura com
sequência independente ou rotina de domínio chamada pelo runtime, revise
explicitamente o grant antes da implantação.

A closure `clarus.capture-source/bk-024/1` segue no baseline
`31cf4222168a8f915c96e441c38ef769bcdfc7da`. A revisão independente ainda deve
reproduzir o harness em projetos descartáveis e conferir a política de
grants e o inventário congelado.
