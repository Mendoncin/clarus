# BK-024 Fase 2 P2 — PostgreSQL 18.7 e pgvector 0.8.6

A referência D31 valida o comportamento do Clarus com PostgreSQL 18.7 e
pgvector 0.8.6 em Linux AMD64. O teste usa volumes novos, credenciais
sintéticas, rede interna e operações explícitas de bootstrap, migrations
e grants. A validação do serviço gerenciado, dos seus privilégios
administrativos, backups e configuração continua fora deste ambiente.
[P1 — Roles e privilégios PostgreSQL](bk-024-p1-postgres.md)

A rodada de 2026-12-10 partiu de uma árvore limpa em
`feat/bk-024-deploy-infrastructure`, no HEAD
`f750823b2a1f81d420eb6b2c81ef39f66333a6ea`. Os testes descartáveis
foram removidos ao fim da rodada. O inventário Docker preexistente
de contêineres e volumes coincidiu antes e depois. Logs, JUnit e
manifestos de execução ficaram em diretórios temporários externos.

## Procedência da imagem

Os manifestos e configurações OCI consultados no Docker Hub em 2026-12-10
identificaram as seguintes combinações.

| Imagem publicada | Digest do índice OCI | PostgreSQL no manifesto Linux AMD64 |
| --- | --- | --- |
| `postgres:18.7-bookworm` | `sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35` | `18.7-1.pgdg12+5`, base escolhida |
| `pgvector/pgvector:0.8.6-pg18` e `0.8.6-pg18-bookworm` | `sha256:2ba9ca5f2e7daa0f0e7723cba1ee9167bab54efd3640516a44ac1a928dd67e7a` | `18.6-1.pgdg12+2` |
| `pgvector/pgvector:0.8.6-pg18-trixie` | `sha256:78bf48b801e792f99e3ac62b5036fd3876e9be48afda16c1e331af1c75ceb2ff` | `18.6-1.pgdg13+2` |
| `pgvector/pgvector:pg18` na consulta ao registro, alias de `1.0.0-pg18` | `sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d` | `18.7-1.pgdg13+5` |
| `pgvector/pgvector:0.8.7-pg18` | `sha256:38681dc6eaf55308e2a4c6de392d131652dcfac70e1263e35cd9b5ea3fe39782` | `18.7-1.pgdg12+2` |

A referência compila pgvector 0.8.6 do commit
`8ee86c96f0fd72390f890aa8a336fda6d3ab4c6c`. O arquivo de código-fonte, os
headers/PGXS do pacote PGDG `18.7-1.pgdg12+5` e o pacote de certificados do
estágio de compilação são verificados por SHA-256. O manifesto da base
para Linux AMD64 é
`sha256:e7213419f07ddec4185ba84d357ab644cf19c52e7ef95ac59ff37cb6c8e1c763`.
O build usa pacotes assinados do snapshot Debian de 2026-12-09,
`OPTFLAGS=""` para portabilidade, timestamps normalizados e compilação
da extensão sem bitcode LLVM. A imagem final incorpora a extensão à base
PostgreSQL, com o entrypoint oficial e sem o toolchain.
[Docker Official Image PostgreSQL](https://hub.docker.com/_/postgres)
· [Imagens do projeto pgvector](https://hub.docker.com/r/pgvector/pgvector/tags)
· [Fonte pgvector v0.8.6](https://github.com/pgvector/pgvector/tree/8ee86c96f0fd72390f890aa8a336fda6d3ab4c6c)
· [Snapshot Debian](https://snapshot.debian.org/archive/debian/20261209T000000Z/)
· [Arquivo histórico PGDG](https://apt-archive.postgresql.org/)
· [Dockerfile P2](../deploy/postgres/p2/Dockerfile)

| Artefato Linux AMD64 | Identidade verificada |
| --- | --- |
| Manifesto OCI local de `clarus-postgres:bk024-p2-18.7-vector0.8.6` | `sha256:ad59f7cc19d083b069718874ac9f862bef91bb5bbc91fb36cc1d7dd0862457f8` |
| Configuração OCI da referência | `sha256:5a49fe042a299d88b4a8523a7d8fd9fe3dacd45382cc0c2efec2b83a16dcb536` |
| `/usr/lib/postgresql/18/lib/vector.so` no contêiner | `sha256:9ceca4674493ab0b873ac503ee6f229b58f32499abc6a0f8cc881918ea146024` |
| Imagem Clarus usada no smoke, índice OCI | `sha256:2ddd68379d97c9c2464be203089e44895f0df2b7a53ddd9e5955f7449cd87dbc` |
| Imagem Redis usada no Compose, digest do registro | `sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b` |

Uma segunda compilação com `--no-cache` confirmou o mesmo manifesto
OCI e a mesma configuração. A inspeção do contêiner confirmou
`linux/amd64`, PostgreSQL 18.7, o `default_version` 0.8.6 e o
carregamento de `vector.so` com a libc da base. A garantia de identidade da
reprodução usa o manifesto e os hashes acima.

## Resultados da referência

| Consulta após o bootstrap | Resultado observado |
| --- | --- |
| `SELECT version()` | `PostgreSQL 18.7 (Debian 18.7-1.pgdg12+5) on x86_64-pc-linux-gnu, compiled by gcc (Debian 12.2.0-14+deb12u1) 12.2.0, 64-bit` |
| `SHOW server_version` | `18.7 (Debian 18.7-1.pgdg12+5)` |
| `SELECT extversion FROM pg_extension WHERE extname = 'vector'` | `0.8.6` |
| `pg_available_extensions` para `vector` | `default_version = 0.8.6` e `installed_version = 0.8.6`, antes de existir `django_migrations` |

O bootstrap instalou a extensão sob `clarus_admin`. As 55 migrations
foram aplicadas explicitamente com `clarus_owner`. O recorder pertencia
ao owner, e o acesso de leitura do runtime apareceu depois de executar
`grants`. A aplicação e a verificação `verify_only` passaram com
`clarus_owner`. A readiness passou nos cinco checks de PostgreSQL,
extensão, migrations, cache e broker.

O upload TXT chegou a `READY` por processamento Celery via Redis e
persistiu um chunk com 1.536 dimensões. O turno respondeu com o
documento esperado como fonte. Criação e edição de Feedback, resumo
institucional, Analytics, Analytics por coortes e revogação de
credencial e sessão de integração passaram. O harness P1 confirmou a
identidade `clarus_app` em API e worker. As chamadas de IA usaram
exclusivamente o provider sintético.

## Comparação com o ambiente atual

A coluna atual usa uma cópia descartável do digest P1
`sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11`.
Os resultados vêm de clusters novos e da mesma sonda. Nenhum volume do
desenvolvimento foi montado.

| Propriedade | Ambiente atual reproduzido | Referência P2 |
| --- | --- | --- |
| PostgreSQL | 18.6, pacote `18.6-1.pgdg12+2` | 18.7, pacote `18.7-1.pgdg12+5` |
| pgvector | 0.8.7 | 0.8.6 |
| Migrations | 55 aplicadas | 55 aplicadas como `clarus_owner` |
| Tipo `vector(1536)` | Inserção e leitura passaram | Inserção e leitura passaram como `clarus_app` |
| Operador de cosseno | `0`, `0.29289321881345254`, `1`, `2` | Mesmas quatro distâncias e ordem via SQL e Django `CosineDistance` |
| Retrieval | Smoke com fonte aprovado | Smoke com fonte e ordenação de `search_chunks` aprovados |
| Roles e grants | Baseline P1 e verificação de grants passaram | Bootstrap, grants, identidade do runtime e harness P1 passaram |

Nos dois clusters, o plano observado de `search_chunks` usou
`Limit → Sort → Nested Loop` e os índices relacionais de
`institution_id` em `documents_chunk` e `documents_document`. A
sonda confirmou zero índices HNSW ou IVFFlat. A comparação usa uma
amostra sintética pequena, sem medir performance de produção.

| Caso na sonda | Comportamento em 18.6/0.8.7 e 18.7/0.8.6 |
| --- | --- |
| Inserção com duas dimensões | `22000` · `expected 1536 dimensions, not 2` |
| Operador com dimensões incompatíveis | `22000` · `different vector dimensions 1536 and 2` |
| Texto inválido | `22P02` · sintaxe inválida para `vector` |
| Elemento `NaN` ou infinito | `22000` · elemento recusado |
| Vetor vazio | `22000` · dimensão mínima de um elemento |
| Embedding `NULL` em `documents_chunk` | `23502` · restrição `NOT NULL` |
| Distância de cosseno a partir de vetor zero | `NaN` |

A versão 0.8.7 corrige um estouro de buffer na construção de IVFFlat
e a combinação de dois estados vazios de `avg(vector)` em execução
paralela. A consulta simples a `avg(embedding)` sobre resultado vazio
retornou `NULL` nos dois clusters. Uma segunda sonda induziu
`Finalize Aggregate → Gather → Partial Aggregate → Parallel Seq Scan`
sobre um filtro sem linhas correspondentes. Nessa execução, 0.8.6
retornou `22000` com `vector must have at least 1 dimension` e 0.8.7
retornou `NULL`. O retrieval do Clarus usa distância de cosseno sem
índice ANN e sem agregação de vetores. No 18.7, o
PostgreSQL também lista correções gerais de integridade e execução
fora da sonda de compatibilidade.
[Changelog do pgvector 0.8.7](https://github.com/pgvector/pgvector/blob/v0.8.7/CHANGELOG.md)
· [Correção de estados vazios](https://github.com/pgvector/pgvector/commit/dc60ae7b1d72fd4fab870a5c97ffec0cb86f85e0)
· [Notas do PostgreSQL 18.7](https://www.postgresql.org/docs/release/18.7/)

## Reproduzir a verificação

Use Bash, Linux AMD64, Docker com BuildKit/Buildx e Compose 2.24.4 ou
superior para os operadores de merge do override. A rodada usou Docker
Engine 29.10.1 rootless, Buildx 0.39.1 e Compose 5.8.1. O build precisa
de acesso ao Docker Hub, ao snapshot Debian, ao PGDG, ao GitHub e ao
índice Python do build da aplicação.
[Regras de merge do Compose](https://docs.docker.com/reference/compose-file/merge/)

Execute a partir da raiz do repositório. Neste exemplo, `rootless` é o
contexto Docker local já configurado. O diretório de evidências fica em
`/tmp`, com permissão privada.

```bash
set -euo pipefail
umask 077
evidence=$(mktemp -d /tmp/clarus-bk024-p2.XXXXXXXX)
export DOCKER_CONTEXT=rootless
reference=clarus-postgres:bk024-p2-18.7-vector0.8.6
app=clarus:bk024-p2-local

BUILDX_NO_DEFAULT_ATTESTATIONS=1 docker buildx build \
  --platform linux/amd64 --build-arg SOURCE_DATE_EPOCH=1796774400 \
  --metadata-file "$evidence/postgres-image.json" \
  --output "type=image,name=$reference,rewrite-timestamp=true" deploy/postgres/p2
docker buildx build --load --platform linux/amd64 \
  --build-arg VCS_REF="$(git rev-parse HEAD)" -t "$app" .

CLARUS_LOCAL_IMAGE=$(docker image inspect -f '{{.Id}}' "$app")
CLARUS_P2_POSTGRES_IMAGE=$(docker image inspect -f '{{.Id}}' "$reference")
export CLARUS_LOCAL_IMAGE CLARUS_P2_POSTGRES_IMAGE
bash deploy/postgres/p2/verify.sh 2>&1 | tee "$evidence/reference.log"
BK024_TEST_COMPOSE_OVERRIDE=compose.bk024-p2.yaml \
  bash deploy/postgres/test.sh 2>&1 | tee "$evidence/p1-harness.log"
```

O verificador escolhe um nome `clarus-bk024-p2-*` novo e confirma a
identidade do cluster antes das migrations. PostgreSQL, Redis e a API
ficam sem portas publicadas. O Django e o worker usam
`deploy/local_settings.py`, que substitui o SDK de IA para as chamadas
do smoke. O padrão P1 mantém `clarus_admin` para o bootstrap,
`clarus_owner` para migrations e grants, e `clarus_app` no runtime.
`--env-file /dev/null` ignora o `.env` real. A sonda vetorial usa
`clarus_app` e reverte a transação com os dados de teste.
[Override P2](../compose.bk024-p2.yaml)
· [Verificador P2](../deploy/postgres/p2/verify.sh)
· [Smoke operacional](../deploy/smoke.py)

Para repetir a comparação, use o digest histórico do Compose P1 em
outro projeto descartável. Se necessário, carregue essa imagem por
digest antes de chamar o script.

```bash
CLARUS_P2_POSTGRES_IMAGE=pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11 \
  bash deploy/postgres/p2/verify.sh --baseline 2>&1 | tee "$evidence/baseline.log"
```

### Limpeza

O verificador chama `down --volumes --remove-orphans` na saída e confere
a ausência de recursos com o label do projeto. Em caso de interrupção
abrupta, use o nome exato impresso no início da rodada e inspecione os
IDs e os labels de projeto dos recursos antes de removê-los. O harness
P1 imprime os nomes dos seus projetos fresh e legacy.

```bash
# Preencha com o nome exibido por verify.sh.
project=clarus-bk024-p2-EXEMPLO
label="label=com.docker.compose.project=$project"
docker ps -a --filter "$label"
docker network ls --filter "$label"
docker volume ls --filter "$label"
docker volume inspect "${project}_postgres" "${project}_media"
# Após conferir os recursos e seus labels, use o mesmo contexto e as mesmas imagens.
docker compose --env-file /dev/null -p "$project" \
  -f compose.yaml -f compose.bk024-p2.yaml down --volumes --remove-orphans
```

## Regressões sistêmicas

| Seleção | Resultado |
| --- | --- |
| Harness P1 em P2 | 8 testes de roles aprovados. Startup com migrations pendentes, bootstrap idempotente, detecção de drift e conversão do volume legado também passaram. |
| R1 | 94 testes Python, 224 JavaScript e verificador BK-024 aprovados. |
| R2 em P2 | 209 aprovados. |
| R3 em P2 | 43 sistêmicos e 4 integrações históricas aprovados, com Redis e worker reais. |
| PostgreSQL especializado em P2 | 65 aprovados. |
| Regressões direcionadas em P2 | 707 aprovadas e 2 casos de integração fora da seleção padrão. A seleção cobre BK-021/022/023/024, embeddings, RAG, indexação, documentos, fontes, saúde, segurança, OpenAPI e observabilidade. |

R4 cobre navegador e renderizadores. O smoke HTTP do P2 cobre os fluxos
institucionais afetados pela troca de banco. R5 é a execução global
histórica de F07 com gates próprios. Ambos ficaram fora da rodada
pela seleção direcionada de compatibilidade PostgreSQL, retrieval e fila.

R1 roda na raiz com Python 3.13, dependências de
`requirements-dev.txt`, Node 24.14.0 e `PYTHONPATH=backend`.

```bash
PYTHONPATH=backend PYTHON_DOTENV_DISABLED=1 \
  python -m tests.run_systemic --profile R1 --output "$evidence/r1"
```

R2/R3 usam o manifesto de recursos descartáveis do BK-023, incluindo
identificadores Docker e PostgreSQL, tmpfs, publicação em loopback com
porta efêmera e, para R3, Redis e sentinela próprios. O preflight local
exige `pgvector/pgvector:pg18` em `Config.Image`. O preflight da CI
exige o digest histórico e um DSN sozinho também é insuficiente.
Para executar a referência com os runners originais, esta rodada
carregou a imagem P2 em um segundo daemon Docker rootless temporário,
aplicou o alias histórico somente nesse daemon e conferiu `.Image`
contra o ID P2 e as versões SQL em cada contêiner. Os subprocessos
usaram o socket privado por um wrapper de `docker` no `PATH`.
O runtime dos testes foi uma cópia local do HEAD sem `.env`.
Para reproduzir, use o provisionamento e o manifesto do runbook BK-023
nesse daemon isolado, com a imagem P2 carregada e o alias em escopo
privado, e execute os perfis sem alterar suas seleções ou guardas.
[Runbook BK-023 P1](bk-023-p1-runbook.txt)
· [Runbook de perfis BK-023](bk-023-p4-runbook.md)

```bash
PYTHONPATH=backend python -m tests.run_systemic --profile R2 \
  --manifest "$manifest_r2" --output "$evidence/r2"
PYTHONPATH=backend python -m tests.run_systemic --profile R3 \
  --manifest "$manifest_r3" --output "$evidence/r3"
```

Os testes especializados de avaliação PostgreSQL usam outro cluster
P2 em tmpfs com `DB_NAME=clarus_eval_p2`, uma role administrativa
sintética dedicada e `CLARUS_DISPOSABLE_PG_CLUSTER` igual ao
`cluster_name` exclusivo iniciado por `postgres -c`, com prefixo
`clarus_hc_`. Use as variáveis `DB_*` explícitas de teste, o SDK
sintético das fixtures e um diretório temporário. As verificações de
identidade do banco e de roles permanecem ativas.

```bash
PYTHON_DOTENV_DISABLED=1 python -m pytest -q -ra \
  --junitxml="$evidence/postgres.xml" backend/tests/test_evaluation_phase_c*_postgres.py
```

Com as mesmas dependências e um cluster descartável novo no P2, a
seleção direcionada foi executada com as variáveis `DB_*` apontadas ao
banco de teste explícito. A fixture global do pytest bloqueia clientes
OpenAI reais.

```bash
PYTHON_DOTENV_DISABLED=1 python -m pytest -q -ra \
  --junitxml="$evidence/focal.xml" \
  backend/tests/test_bk0{21,22,23,24}_capture_contract.py \
  backend/tests/test_{embeddings,rag,indexing,indexing_unit,documents,documents_api,document_processing,document_processing_api,conversation_sources,conversations_flow_api,health,security_deployment,security_documents,security_admin,openapi}.py \
  backend/tests/test_{feedback,integration,institution,institution_analytics}_openapi.py \
  backend/tests/test_observability*.py
```

## Limitações herdadas

| Item do P1 | Encaminhamento |
| --- | --- |
| F-02 | A reconciliação corrige drift de grants sem registro próprio. Encaminhado ao P6. |
| F-03 | Antes de qualquer migration de criação de tabela, verificar sua cobertura pela política de grants. O P2 aplica as 55 migrations existentes. |
| F-04 | A role legada desativada em volumes convertidos segue para a preparação do PostgreSQL gerenciado. |
| N-01 e N-02 | Pendências documentais encaminhadas ao P6. |

A revisão independente deve reconstruir a imagem sem cache, conferir
manifesto, configuração e versões SQL, executar o smoke e o harness P1
em projetos novos e confirmar a remoção dos volumes pelo label de
projeto. A revisão pode inspecionar a sonda de agregação em um cluster
descartável com `vector` instalado, antes de coletar estatísticas da
tabela, para favorecer a agregação parcial com filtro sem correspondências.

```sql
CREATE TABLE probe (id integer, embedding vector(3)) WITH (parallel_workers=2);
INSERT INTO probe SELECT n, '[1,0,0]'::vector FROM generate_series(1,10000) AS n;
SET min_parallel_table_scan_size = 0;
SET parallel_setup_cost = 0;
SET parallel_tuple_cost = 0;
SET max_parallel_workers_per_gather = 2;
EXPLAIN (COSTS OFF) SELECT avg(embedding) FROM probe WHERE id < 0;
SELECT avg(embedding) FROM probe WHERE id < 0;
```
