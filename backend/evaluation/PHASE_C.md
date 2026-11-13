# BK-020 T08 — operação manual das avaliações

A Fase C conecta o corpus sintético validado e os avaliadores puros ao pipeline
RAG existente. A interface é exclusivamente `manage.py evaluate_rag`. Não há
endpoint, dashboard, Celery, integração analítica, persistência de runs em banco,
comparador, juiz ou aprovação automática de baseline.

D-21 (orçamento explícito) e D-22 (operação técnica em banco dedicado) estão
aprovadas. D-08 e D-25 permanecem intactas. Dataset 2.0.0, 48 casos (36 dev,
12 holdout), corpus 1.0.0, splits, digests e pendências humanas não mudam.
Testes com provider falso não constituem baseline paga nem avaliação semântica
real do modelo. Ver [relatório técnico](PHASE_C_REPORT.md).

## CLI

Execute a partir de `backend/`, usando as dependências existentes:

```bash
python manage.py evaluate_rag validate
python manage.py evaluate_rag prepare-corpus --dry-run
python manage.py evaluate_rag run --dry-run --split dev --limit-cases 2
```

`validate` conserva o fluxo offline da Fase A: não importa o runner, não consulta
banco, não executa checks Django, embeddings, geração, DNS ou rede. A alternativa
sem inicializar Django continua `python -m apps.documents.evaluation validate`.
O parser standalone continua oferecendo somente `validate`.

As operações novas aceitam:

| Argumento | Contrato |
|---|---|
| `--manifest`, `--dataset`, `--identities`, `--previous-dataset` | Validação existente, dentro de `backend/evaluation`; runner limitado aos digests aprovados |
| `--split dev\|holdout\|all` | Default dev; holdout somente explícito |
| `--limit-cases N` | Inteiro positivo; limita a seleção depois dos filtros |
| `--case-id ID` | Repetível; IDs precisam existir no split escolhido |
| `--max-tokens N` | Inteiro positivo obrigatório para operação potencialmente paga; sem default |
| `--max-attempts N` | Default 1; de 1 a 3 tentativas por caso, somente erros transitórios |
| `--report PATH` | Novo relatório privado; nunca sobrescreve arquivo existente |
| `--database-identity PATH` | Identidade provisionada fora do banco, obrigatória na operação real |
| `--institution-slug SLUG` | Opcional, namespace `clarus-eval-...`; identidade completa conferida |
| `--dry-run` | Estimativa offline, sem escritas de negócio ou provider |

A seleção usa ordem crescente de `case_id`. O relatório registra total do dataset,
disponíveis no split, IDs selecionados e omitidos por limite. Não há amostragem
aleatória nem resume. Os filtros de casos não reduzem o corpus preparado.
`prepare-corpus` sempre prepara exatamente os dez arquivos autorizados.

O holdout não deve ser usado para ajustar parâmetros ou prompts. A CLI exige
seleção explícita; a governança de acesso e de tuning pertence à operação.
Permanecem os cinco holdouts com evidência compartilhada com dev e as pendências
N-04 de [METHODOLOGY.md](METHODOLOGY.md).

## Banco e storage dedicados

A operação real exige `--settings=config.settings.evaluation`. DEBUG não é prova
de isolamento; esse perfil usa DEBUG=False. Não sirva esse perfil por HTTP.
Ele não cria banco, não aplica migrations e não instala pgvector automaticamente.

A provisão é responsabilidade técnica externa ao runner:

1. Criar um PostgreSQL descartável/dedicado com pgvector, com nome
   `clarus_eval_...`. Nos testes integrados, aceita-se `test_clarus_eval_...`.
2. Aplicar as migrations existentes usando a conta administrativa de schema.
3. Provisionar uma role `clarus_eval_...` sem SUPERUSER, CREATEDB ou CREATEROLE,
   que **não seja dona do banco**, nem membro direto/transitivo de roles nessas
   quatro condições. Conceder CONNECT, USAGE do schema e somente
   SELECT/INSERT/UPDATE/DELETE nas tabelas e USAGE/SELECT nas sequences necessárias.
   Não dar à role operacional autorização para administrar o marcador do banco.
4. O administrador do banco grava um UUID novo no comentário do banco:
   `COMMENT ON DATABASE <nome> IS 'clarus-ai-evaluation:<uuid>'`.
5. Capturar a identidade diretamente desse PostgreSQL e manter um arquivo privado,
   separado do `.env`, do repositório e do storage de anexos.
6. Exportar explicitamente `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
   e as credenciais de provider destinadas à avaliação, antes da execução. Não
   reutilizar as credenciais ou os dados de um banco de desenvolvimento institucional.

Formato exato do arquivo de identidade (substituir todos os valores pela
identidade efetivamente provisionada; estes valores são ilustrativos):

```json
{
  "database": "clarus_eval_exemplo",
  "user": "clarus_eval_operador",
  "host": "127.0.0.1",
  "port": "55439",
  "server_address": "172.17.0.2",
  "server_port": 5432,
  "database_oid": 16384,
  "marker": "f798785d-b360-45b2-9240-8711ddc3dc05"
}
```

`host` e `port` são a conexão configurada; `server_address` e `server_port`
correspondem a `inet_server_addr()` e `inet_server_port()` dentro do PostgreSQL.
Podem ser diferentes em containers. `database_oid` vem de `pg_database.oid`.
A CLI compara também `current_database()`, `current_user`, `session_user`,
pgvector e o comentário real. Nome, flag, DEBUG ou slug isoladamente não liberam
execução. Um arquivo ou marcador falsificado por um administrador não é contido
por uma prova criptográfica; o objetivo é impedir configuração acidental insegura,
com administração e shell confiáveis. Não há `--force`.

O perfil utiliza FileSystemStorage local e um diretório específico de avaliação,
por default `<temp>/clarus-ai-evaluation-media`. Pode ser configurado por
`CLARUS_EVALUATION_MEDIA_ROOT`, sempre fora do repositório e sem publicação web.
A guarda verifica que o storage local corresponde ao MEDIA_ROOT e está fora do
repositório; permissões criadas pelo perfil são 0600/0700 onde o SO as suporta.
A operação deve restringir ACLs no Windows e evitar qualquer mapeamento público.

Um advisory lock de sessão impede duas CLIs de avaliação simultâneas no banco.
A CLI recusa Institutions fora do namespace, usuários, conversas, integrações,
mensagens e outros dados de negócio. A tabela global `KnowledgeGapCaptureEpoch`,
semeada pelas migrations mesmo em banco vazio, é configuração e não uma fonte
de avaliação. Não há leitura de mensagens ou Analytics para formar métricas.
Todas as Institutions e seus arquivos são conferidos contra o manifest sintético,
inclusive quando abrigam variantes diferentes de índice. Bancos com outro corpus
não autorizado precisam de provisionamento separado.

Não há produção real presumida nem URLs/credenciais de produção inventadas.
Settings de produção ou importação desse perfil de produção recusam a operação.
Acesso ao shell, credenciais, ACLs, backup e descarte seguro cabem à operação
futura. A CLI não implementa RBAC adicional.

## Preparação e índice

Depois da provisão e da escolha explícita do teto pelo operador:

```bash
python manage.py evaluate_rag prepare-corpus \
  --settings=config.settings.evaluation \
  --database-identity /caminho/privado/identidade.json \
  --max-tokens "$TETO_ESCOLHIDO_PELO_OPERADOR"
```

As verificações offline e operacionais precedem escritas de negócio e provider.
A operação C aceita exclusivamente as identidades/digests aprovados do corpus
1.0.0 e dataset 2.0.0, fixados no código novo do runner a partir dos artefatos
aprovados. Um manifest alternativo com hashes recalculados não autoriza novos
dados. Os flags de paths podem selecionar cópias idênticas dentro da raiz permitida;
a incorporação de outro corpus/dataset exige revisão própria e atualização explícita
da allowlist de artefatos. Isso não modifica o validador genérico offline da Fase A.
A CLI cria a Institution fictícia, Assistants primário/decoy e os Documents e
DocumentFiles do manifest. Description armazena metadados exclusivos da avaliação,
sem novos campos ou migrations. A tradução nunca usa apenas o nome exibido:
exige institution, assistant, `document_key`, variante, arquivo associado,
tamanho e SHA-256 do conteúdo.

`processing.process_document(id, file_id, processing_generation)` é executado de
forma síncrona. Somente a publicação downstream de indexação é suprimida no escopo
da CLI; o runner chama explicitamente `indexing.index_document(id, attempt)`.
Nenhuma task Celery é despachada. O código de produção não foi alterado.

O processed_text produzido realmente pelo serviço precisa coincidir com seu
SHA-256 aprovado; todas as âncoras são revalidadas antes de indexar. A indexação
é individual, somente sobre IDs resolvidos do manifest. O runner nunca executa
`index_documents --all` nem limpeza global.

A identidade da variante inclui versão/digest do corpus, hashes dos arquivos e
textos processados, hash do módulo chunker, modelo e dimensões de embeddings e
hash canônico dos textos dos chunks. O conjunto persistido registra ainda um
digest por documento de posições, textos, modelo e vetores efetivamente lidos do
PostgreSQL. IDs de banco são referências transitórias.

Mesmo corpus/configuração reconhece os Assistants, Documents e chunks, sem
processar, duplicar ou chamar embeddings novamente. Outra variante recebe por
default outra Institution `clarus-eval-<prefixo-do-digest>`. Um slug fornecido com
variante incompatível é recusado. Nada é apagado ou reindexado para corrigir uma
incompatibilidade. Uma preparação interrompida com Document READY sem índice
pode ser preparada novamente com novo orçamento explícito. Estado incompatível,
processamento falho ou índice sem digest final exige diagnóstico operacional;
não há reparo automático. Falha entre storage e transação pode deixar arquivo
órfão; a CLI não apaga arquivos automaticamente.

## Run, adapters e observações distintas

```bash
python manage.py evaluate_rag run \
  --settings=config.settings.evaluation \
  --database-identity /caminho/privado/identidade.json \
  --split dev --limit-cases 2 \
  --max-tokens "$TETO_ESCOLHIDO_PELO_OPERADOR"
```

Por caso, a CLI resolve Assistant, confere escopo/índice, executa `search_chunks`
com limite 20 e depois chama `rag.answer_question(assistant=..., question=...,
max_output_tokens=<ceiling configurado>)`. Não reutiliza o embedding entre essas
chamadas. Não altera geração, retrieval ou seleção do RAG.

O adapter observa separadamente os candidatos da busca diagnóstica e os da busca
interna real. A interceptação fica limitada à CLI sequencial, restaurada em finally.
Todos os candidatos internos são verificados antes de geração. A entrada efetiva
de geração é conferida contra `_build_input`/`_select_context` existentes.
O contexto de avaliação vem de `RAGResult.sources` e seus chunks, nunca de top-5
inventado. O conjunto de IDs precisa coincidir com a seleção real observada.

Sources agrupa documentos e pode mudar a ordem global dos chunks; sua ordem não
é ranking. Registra contexto fornecido ao modelo, sem provar uso ou atribuição
por afirmação. Não há extensão de `Message.sources` nem gravação de Message.

O adapter mapeia todos os chunks do documento em sua posição lógica usando
`map_chunks` e `ChunkReference` da Fase A. Preserva intervalos Unicode [start,end),
overlap e ambiguidades. Texto ausente ou alinhamento ambíguo produz `invalid_span`,
sem métrica semântica. Nenhum offset ou correspondência aproximada é fabricado.

Prefixos iguais das duas buscas são evidência de observações comparáveis, sem
provar igualdade dos embeddings. Prefixos divergentes registram causa desconhecida;
ambos os rankings e o contexto são preservados. A Selection loss dependente da
comparação fica inconclusiva, mantendo o cálculo bruto da Fase B em
`cross_observation_selection_loss`. Hit/MRR continuam descrever o diagnóstico;
coverage continua descrever o contexto real. Não há atribuição automática de
causa ao modelo. Os diagnósticos internos distinguem remoção por score, parada
por orçamento de contexto e candidatos não visitados após essa parada, usando
entradas reais e a saída conferida do seletor. Essas explicações não são
transferidas à outra busca nem transformadas em trace causal fictício dela.
Índice é revalidado antes e depois do caso; diferenças provocam falha de contrato.

### B-01: isolamento

Documento/chunk fora do manifest, cross-tenant, cross-assistant, decoy no escopo
principal ou documento não READY provoca incidente explícito e aborta a run.
Não é baixa doc-precision. O caso fica fora dos denominadores semânticos; os
restantes ficam skipped com motivo. Relatórios registram tipo, caso, componente,
referência estável autorizada quando disponível e ação; não registram nome/texto
estrangeiro ou mensagens arbitrárias de exceção.

### B-02: catálogo adversarial global

O corpus é validado integralmente. O runner reconstrói o catálogo usando os helpers
públicos existentes: seletor `adversarial_evidence_groups` e `resolve_anchor`,
incluindo todos os casos e os canários do manifest. A Fase A mantém seu catálogo
interno sem API pública de exportação; não houve alteração nesse contrato.
Spans estáveis são passados explicitamente a `prepare_case(..., adversarial_spans=...)`.
O contexto continua limitado ao Assistant do caso. Conteúdo hostil declarado em
outro caso permanece rastreável e nunca vira evidência positiva D-25.

### B-03: supported_by

O contrato efetivo A/B permite referências required e supporting, mas exige pelo
menos um required para cada fato. Referências somente supporting continuam
inválidas; nenhuma regra do schema ou dado foi alterada. Cada grupo positivo
referenciado tem disponibilidade própria em `groundedness.required_facts.context_groups`;
`context_evidence_available` combina esses suportes conforme o avaliador existente.
Required-coverage mantém somente os grupos required no denominador. Disponibilidade
de supporting não certifica suporte semântico nem aumenta cobertura obrigatória.
Referência adversarial é recusada.

## Orçamento, usage, retries e dry-run

Não existe teto global default. `--max-tokens` é obrigatório, positivo e definido
pelo operador antes de qualquer preparação/run potencialmente paga, inclusive
reexecução idempotente. Nenhuma execução paga foi feita nesta implementação.

No escopo dos serviços de avaliação, um wrapper OpenAI observa cada `create` efetivo,
inclusive cada batch de embeddings e cada repetição. Os serviços reais continuam
com SDK retries=0. Antes da chamada, reserva-se:

- Embeddings: soma dos bytes UTF-8 de cada texto, mais 32 por item e 1024 de margem.
- Geração: bytes UTF-8 da entrada e instructions reais, mais o limite explícito
  de saída e 1024 de margem de framing.

Isso é um **teto de estimativa local**, mais conservador que caracteres/4, não uma
medição exata nem garantia absoluta de tokens faturados. O limite de saída é
passado ao provider; tokens de entrada/framing dependem da contabilidade dele.
Não se calculam preços em moeda nem se presume preço/modelo vigente.

Quando usage confiável tem inteiros não negativos e totais consistentes,
reconcilia-se a reserva. A telemetria bruta é observada no SDK porque o serviço de
embeddings retorna apenas vetores. Se não houver usage confiável, conserva-se a
reserva integral; erros ambíguos também conservam a reserva. Se usage exceder a
estimativa, registra-se o excesso e bloqueiam-se novas chamadas. Chamadas recusadas
ficam registradas com demanda e saldo. Não se atribui custo zero a uma tentativa
com erro ou interrupção.

O relatório separa embeddings do corpus, queries, geração, input/output/total
observados, reservas, estimativas, saldo e recusas. Cada tentativa possui seu
ledger de chamadas. Uma retry executa novamente o fluxo do caso e reserva cada
nova chamada; o sucesso posterior não apaga as tentativas anteriores.

Só timeout, 408/409/429, conexão e 5xx admitem retry de caso, limitada por
`--max-attempts` e pelo orçamento. Não há sleep/backoff infinito. Preparação não
faz retry automático: uma nova invocação é operacional, validada e orçamentada.
401/403 abortam imediatamente. SDK retries precisam permanecer desativadas.
Credencial ausente também impede a operação real.

`--dry-run` valida e estima sem abrir banco, consultar rede, preparar objetos,
embeddings ou geração. Mostra versões/digests, split/IDs, documentos, chunks,
modelos, chamadas estimadas, tokens e viabilidade se um teto tiver sido fornecido.
Assume todos os documentos por preparar e nenhuma reutilização de índice;
a estimativa de geração usa todos os chunks e margem de markup. Registra essas
incertezas. Grava somente relatório privado com status `dry_run`, sem baseline
ou respostas fictícias.

## Falhas, interrupção e relatórios

| Outcome | Tratamento |
|---|---|
| evaluated | Observação estrutural válida; sem certificação semântica automática |
| skipped | Não executado, dry-run, restante após aborto ou interrupção |
| infra_timeout / infra_rate_limited / infra_provider_unavailable | Excluídos dos denominadores semânticos; retry somente transitório |
| infra_auth | Aborta; não faz retry |
| infra_database_error | Falha de PostgreSQL/query/transação; interrompe sem retry, run incomplete; não é falha do provider |
| dataset_invalid / corpus_incompatible | Ground truth/entrada incompatível; não é falha do modelo |
| budget_exhausted | Interrompe antes da próxima chamada; run incompleta |
| isolation_violated | Incidente de segurança; aborta |
| index_integrity / invalid_span / context_inconsistent | Falha estrutural; aborta sem métrica semântica |
| internal_error | Interrompe e preserva relatório, sem expor a exceção arbitrária |

Casos com tentativa infra e sem avaliação final contam como infraestrutura, mesmo
se a retry for impedida depois por orçamento. Infra recuperada com avaliação válida
permanece no histórico de tentativas e não conta como caso perdido.

O resumo usa `10 * I > N`: 1/10 não excede; 2/10, 1/9 e 5/48 excedem; 4/48 não.
Qualquer caso perdido mantém a run `incomplete`, mesmo abaixo do limiar.
Aborto fatal tem status operacional `aborted` e `completeness: incomplete`;
essa precedência preserva a exigência específica de aborto por autenticação ou
isolamento. A flag do limiar permanece explícita no resumo. Não há média contendo
zeros para falhas de infraestrutura, contrato ou casos omitidos.

Cada invocação tem UUID novo, UTC, duração, commit/dirty, dataset/case digests,
manifest/corpus/textos, variante/índice, configuração e prompts por digest,
modelos configurados/observados, temperatura ausente, reasoning declarado,
max_output_tokens, rankings, contexto, fontes, spans, avaliadores puros, incidentes,
latência, tentativas e orçamento. Schema: `clarus.ai-evaluation.run/1`.
Seleção e corpus são reproduzíveis; saídas do LLM podem variar.

Resumo usa média aritmética por caso somente sobre valores `computed` dos casos evaluated e conserva estados
N/A/inconclusive/human_review_pending e denominadores por dimensão. Não produz
nota única. Groundedness determinística não equivale a veredito semântico;
`answered` em unanswerable não equivale automaticamente a alucinação.

Por default, relatórios ficam em `<temp>/clarus-ai-evaluation/<uuid>.json`, fora de
repositório, media e static. Diretório/arquivo são privados onde o SO permite.
Destinos existentes são recusados, inclusive uma baseline aprovada. Paths fornecidos
precisam ser privados e não publicados; o runner não identifica todo servidor
web arbitrário. ACLs e retenção são responsabilidade operacional.

A escrita segue o padrão F05 (arquivo temporário e replace), acrescentando flush,
fsync de arquivo e, em POSIX, do diretório. O relatório inicial já é JSON válido.
Cada caso/tentativa atualiza o parcial. Ctrl-C conserva reservas, último caso,
lacunas e status incomplete. Falhas de escrita preservam o último JSON completo,
quando o storage permite atomic replace. Falhas de disco/energia/SIGKILL não têm
garantia universal de durabilidade. Não há retomada automática.

## Validação e fases seguintes

As suites C bloqueiam clientes OpenAI reais pelo guard autouse existente. Os testes
PostgreSQL precisam de banco descartável `test_clarus_eval_*`; fora dele são skipped
explicitamente. Não substitua testes de pgvector/tenant/indexação por SQLite.
Os testes exercitam a role não privilegiada com fixture administrativa exclusiva
do banco de testes; isso não é uma via de bypass no management command.

```bash
python -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py -q
python -m pytest backend/tests/test_evaluation_phase_c.py -q
# Somente após configurar o PostgreSQL descartável e TEST.NAME correspondente:
python -m pytest backend/tests/test_evaluation_phase_c_postgres.py --reuse-db -q
python -m pytest backend/tests/test_rag.py -m django_db --reuse-db -v
ruff check .
ruff format --check .
python backend/manage.py check --settings=config.settings.evaluation
python backend/manage.py makemigrations --check --dry-run --settings=config.settings.evaluation
git diff --check
```

A lista exata dos seis testes equivalentes, o ambiente realmente usado, os
resultados, a matriz C-01–C-24 e os critérios individuais constam do relatório.
Não se declara acesso ao relatório independente da Fase B não localizado.

Fases D/E poderão consumir relatórios para comparação/regressões, juiz e revisão
humana futura, sob seus próprios contratos. Nenhuma dessas funcionalidades foi
implementada. Não há baseline real paga nem aprovação humana independente criada
pela Fase C.


## Hardening focalizado C-01–C-05

Esta atualização preserva a arquitetura aprovada, D-21/D-22 e as limitações
metodológicas. Evidências, mutações e critérios AC-H01–AC-H19 constam de
[PHASE_C_HARDENING_REPORT.md](PHASE_C_HARDENING_REPORT.md). O relatório original
da implementação continua histórico; a suíte global não é apresentada como aprovada.

- Catálogo: o teste acrescenta um segundo span hostil em uma cópia descartável
  validada, declarado somente em outro caso. Remover a propagação global deve
  fazer esse diagnóstico desaparecer e o teste falhar; o canário do manifest
  não pode mascarar a regressão. Evidência required/supporting não sobreposta
  no mesmo documento continua válida. Corpus e dataset versionados não mudam.
- Privilégios: testes reais verificam role permitida e recusa específica de
  SUPERUSER, ownership, CREATEDB e CREATEROLE, com as demais guardas válidas.
  As alterações privilegiadas exigem um cluster descartável com identidade
  explícita em `CLARUS_DISPOSABLE_PG_CLUSTER` e `SHOW cluster_name` coincidentes,
  além do banco `test_clarus_eval_*`. Sem essa infraestrutura, os testes novos
  de privilégios são skipped explicitamente; não se substituem por SQLite.
  Essa variável é apenas uma proteção do harness de testes, não uma opção da CLI.
- Fontes: o runner verifica o escopo de todos os documentos em RAGResult.sources
  antes da comparação estrutural dos IDs selecionados. Decoy/cross-tenant/fonte
  fora do manifest geram isolamento; inconsistências autorizadas continuam
  context_inconsistent. Ambos os caminhos conservam o aborto seguro.
- Retry: generation_input é metadado de entrada (digest e IDs), não um contador
  de tokens. É limpo antes de cada tentativa e registrado separadamente no
  histórico de attempts; None significa que a tentativa não chamou geração.
  O ledger de tokens continua acumulado. Usage observado, estimativa e reserva
  conservada são grandezas distintas; uma reserva ambígua não é liberada pela
  limpeza desse metadado. Não há mudança no algoritmo de orçamento.
- Banco: DatabaseError e subclasses, incluindo OperationalError de timeout,
  recebem infra_database_error, separado de timeout/rate limit/auth do provider
  e dos incidentes de isolamento. A categoria integra INFRA e a regra de
  incompletude existente. Erros trazem fase fixa da execução, tipo de exceção,
  outcome e indicador failed; o case_id permanece no registro do caso.
  Não se gravam mensagens arbitrárias, SQL, DSN, senhas, chaves ou headers.

Os testes de mutação compilam funções isoladas em memória com mudanças únicas,
restauradas após cada teste. Nenhum arquivo do pipeline é modificado para executar
mutações. O controle de acesso ao shell/credenciais e as ACLs continuam sob
responsabilidade dos operadores técnicos.

## Remediação C.2 — memberships, ownership e tentativas

A atualização C.2 e suas evidências constam de
[PHASE_C_C2_REPORT.md](PHASE_C_C2_REPORT.md). A nota C.1 acima e seu relatório
continuam históricos. A guarda de privilégios agora rejeita atributos diretos e
memberships diretas ou transitivas em roles SUPERUSER, CREATEDB, CREATEROLE ou na
proprietária real do banco conectado. A propriedade vem de `pg_database.datdba`;
os atributos vêm de `pg_roles`. A consulta verifica os OIDs de `session_user` e
`current_user` com `pg_has_role(..., 'MEMBER')`.

MEMBER inclui associação indireta, mesmo sem disponibilidade imediata dos
privilégios. USAGE diz respeito à herança; SET, à possibilidade de assumir a role.
A política aprovada recusa a membership inclusive com INHERIT FALSE e SET FALSE.
SUPERUSER, CREATEDB e CREATEROLE não são herdados como privilégios ordinários.
Ver [funções PostgreSQL 18](https://www.postgresql.org/docs/18/functions-info.html),
[membership](https://www.postgresql.org/docs/18/role-membership.html) e
[pg_auth_members](https://www.postgresql.org/docs/18/catalog-pg-auth-members.html).
Não se executa SET ROLE na guarda; os testes usam esse comando somente no cluster
descartável para reproduzir R1/R2. Identidades efetiva e de login devem também
coincidir com a identidade externa já exigida pelo contrato.

Metadados ausentes, incompletos ou inacessíveis recusam a operação. Os serviços
públicos de preparação e execução de caso validam a conexão antes do trabalho,
revalidam antes de SQL e de cada chamada ao provider e recusam troca da conexão
física durante a operação. Não há autorização global em cache. Os testes reais
cobrem alteração de membership durante uma operação e reconexão antes de escrita.

A política continua limitada às quatro condições aprovadas. BYPASSRLS,
REPLICATION e roles predefinidas de acesso ao servidor não foram acrescentadas
como condições de recusa. Esta guarda evita uso operacional acidental de conexões
privilegiadas; ela pressupõe administradores e servidor confiáveis e não contém
um administrador PostgreSQL deliberadamente malicioso.

Cada chunk de RAGResult.sources é consultado por PK no banco, com seu Document
real, antes da comparação estrutural da seleção. Verificam-se documento declarado,
documento real, Institution, Assistant, READY e snapshot do índice. Um chunk decoy
disfarçado sob document_id autorizado gera isolamento explícito, aborto e ausência
de scoring. Chunk inexistente ou documento declarado diferente também são
recusados. Nomes, texto estrangeiro e mensagens arbitrárias não vão ao relatório.

Cada tentativa limpa ranking diagnóstico, retrieval interno, contexto, fontes,
resposta, avaliação, diagnósticos e generation_input. As observações anteriores
ficam somente no histórico de attempts, com fase e ledger próprios. Ausência é
None no histórico; não se preenche uma tentativa com dados anteriores. Consumo
observado, estimativas e reservas continuam acumulados: limpar observações não
libera reservas de chamadas ambíguas. Ctrl-C preserva o JSON parcial e o histórico.

InterfaceError não deriva de DatabaseError no Django utilizado; ambos são
classificados explicitamente como infra_database_error, sem retry de provider.
OperationalError continua incluído. Provider, contrato/isolamento e erro interno
continuam categorias distintas e sanitizadas.

O catálogo de segurança percorre todos os casos validados, inclusive holdout,
antes da seleção dev. O teste C.2 declara o segundo span hostil exclusivamente em
RAG-0004 (holdout) numa cópia descartável e executa somente RAG-0001 (dev).
Isso não executa/scora holdout nem autoriza tuning com seus rótulos. A evidência
positiva não sobreposta permanece válida; o span hostil não recebe crédito D-25.
Remover memberships, ownership real, InterfaceError, limpeza por tentativa ou
limitar o catálogo ao dev é detectado pelas mutações focalizadas.

### PostgreSQL descartável para os testes C.2

Pré-requisitos: Docker operacional, imagem pgvector/pgvector:pg18, dependências
backend já instaladas e portas livres. Nesta rodada foram usados PostgreSQL
18.6 e pgvector 0.8.7. O bootstrap usa postgres apenas no cluster novo; a fixture
C.2 autentica uma conexão Django nova com role LOGIN não privilegiada. Roles de
teste são aleatórias, criadas/removidas no próprio teste, com owner e comentário
restaurados em finally. Não execute esse bloco num cluster compartilhado.

Exemplo Bash a partir da raiz, com Python/venv ativado (no Windows adapte apenas
a ativação e export de variáveis para PowerShell):

```bash
eval_pg_password=$(python -c 'import secrets; print(secrets.token_urlsafe(24))')
eval_cluster=clarus_hc_$(python -c 'import secrets; print(secrets.token_hex(12))')
docker run --rm --name clarus-bk020-c2-postgres \
  --label clarus.purpose=bk020-c2-disposable \
  --label clarus.hc.marker="$eval_cluster" \
  -e POSTGRES_PASSWORD="$eval_pg_password" -p 127.0.0.1:55459:5432 \
  -d pgvector/pgvector:pg18 postgres -c cluster_name="$eval_cluster"
# Aguarde pg_isready retornar sucesso antes dos comandos seguintes.
docker exec clarus-bk020-c2-postgres pg_isready -U postgres
docker exec clarus-bk020-c2-postgres psql -U postgres -c 'CREATE DATABASE clarus_eval_c2'
docker exec clarus-bk020-c2-postgres psql -U postgres -c 'CREATE DATABASE test_clarus_eval_c2'
docker exec clarus-bk020-c2-postgres psql -U postgres -d clarus_eval_c2 -c 'CREATE EXTENSION vector'
docker exec clarus-bk020-c2-postgres psql -U postgres -d test_clarus_eval_c2 -c 'CREATE EXTENSION vector'
export DB_HOST=127.0.0.1 DB_PORT=55459 DB_NAME=clarus_eval_c2 DB_USER=postgres
export DB_PASSWORD="$eval_pg_password" CLARUS_DISPOSABLE_PG_CLUSTER="$eval_cluster"
export DJANGO_SETTINGS_MODULE=config.settings.test OPENAI_API_KEY=''
python -m pytest backend/tests/test_evaluation_phase_c2_postgres.py --reuse-db -q -vv
python -m pytest backend/tests/test_evaluation_phase_c2.py --reuse-db -q
# Descarte apenas o container criado acima; --rm remove seu volume anônimo.
docker stop clarus-bk020-c2-postgres
unset DB_PASSWORD eval_pg_password CLARUS_DISPOSABLE_PG_CLUSTER
```

pytest aplica as migrations existentes no banco de teste; não há migration nova.
Confirme versões com SELECT version() e pg_extension.extversion. As fixtures
exigem nome test_clarus_eval_*, ausência de transação externa, marcador
CLARUS_DISPOSABLE_PG_CLUSTER com prefixo clarus_hc_ e SHOW cluster_name idêntico.
Sem o marcador, os cenários privilegiados são skipped com motivo explícito;
marcador presente e conexão incompatível causam falha. Skip não demonstra a
propriedade: C.2 exige execução real sem skips. Confirme que o container e volume
foram removidos e não retenha credenciais efêmeras em logs ou arquivos versionados.

As 602 falhas/erros globais foram identificadas pela revisão anterior como
preexistentes à Fase C. Isso não equivale a aprovação global; esta remediação
usa regressões pertinentes e não corrige BK-019/F07. Permanecem as limitações
metodológicas, revisão humana pendente e ausência de baseline paga.
