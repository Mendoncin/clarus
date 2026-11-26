# BK-020 — relatório de remediação C.2

## 1. Executive Summary

Remediação focalizada C1-01–C1-07 sobre a working tree C.1, sem reconstruir o
runner. Foram corrigidos memberships privilegiadas, ownership real dos chunks,
InterfaceError e estado de retry; o catálogo global ganhou cobertura holdout →
dev. PostgreSQL real: 39 testes C.2 passaram; testes determinísticos C.2: 11.
As cinco mutações foram detectadas pelo motivo específico esperado. A regressão
conjunta passou com 955 testes, zero falhas/erros/skips. Descarte do cluster:
ver seções 16/25.

Não houve baseline paga, chamadas OpenAI reais, revisão humana de ground truth,
commits, staging ou push. A suíte global não é declarada aprovada.

## 2. Repository Baseline

Branch `feat/bk-020-ai-evaluation`; HEAD
`e5f6111a32c93cd5d78b618cd223d055ed40e050`.
Inicialmente havia modificações C.1 em reporting.py, runner.py e PHASE_C.md;
arquivos novos PHASE_C_HARDENING_REPORT.md e os dois módulos de testes hardening.
Staging vazio. Esses seis arquivos foram copiados, com hashes e diff, para
`%TEMP%/clarus-bk020-c2/c1-baseline` antes das alterações C.2. Não se voltou ao HEAD.
Não foram encontradas instruções AGENTS.md aplicáveis.

A recuperação inspecionou os arquivos locais e evidências privadas da rodada
interrompida. Não foi encontrado arquivo Python/JSON parcialmente gravado. Docker
Desktop estava operacional; criou-se um cluster novo, sem iniciar ou modificar
containers institucionais. O shutdown anterior não exigiu descarte de alterações.
Os relatórios históricos continuam históricos, inclusive o relatório C.1.

## 3. Findings Matrix

| Finding | Causa confirmada | Correção mínima / evidência | Estado |
|---|---|---|---|
| C1-01 HIGH | Apenas atributos diretos, sem memberships | Consulta OIDs + MEMBER, sessão/role efetiva, preflight nos serviços, R1/R2/transitivos e M1 | Resolvido |
| C1-02 LOW | Fonte podia declarar documento permitido com chunk de outro documento | in_bulk real com Document, validação de todos os relacionamentos antes de seleção; M2 | Resolvido |
| C1-03 LOW | InterfaceError não deriva de DatabaseError | Tupla explícita na taxonomia; três classes DB e M3 | Resolvido |
| C1-04 LOW | Ranking/trace permaneciam no registro entre tentativas | Limpeza por tentativa e snapshots no histórico; T1–T7 e M4 | Resolvido |
| C1-05 LOW | Falta de teste cross-split | Segundo span exclusivamente holdout, avaliação somente dev e M5 | Coberto |
| C1-06 LOW | PostgreSQL poderia ser skipped por ambiente | Cluster dedicado descartável, autenticação real da aplicação, 39 cenários sem skips | Executado |
| C1-07 LOW | Documentação não refletia proteção/limites | PHASE_C.md e este relatório, sem reescrever C.1 | Atualizado |

## 4. C1-01 Root Cause

A consulta anterior rejeitava SUPERUSER, CREATEDB, CREATEROLE e ownership da role
atual, mas uma role sem esses atributos podia ser membro de outra privilegiada.
O mesmo defeito permitia alcançar a proprietária do banco. A validação direta foi
preservada e complementada; não se depende de uma role chamada postgres.

## 5. PostgreSQL Membership Semantics

Servidor testado: PostgreSQL 18.6; extensão vector 0.8.7. `pg_has_role` com MEMBER
identifica associação direta/transitiva independentemente da disponibilidade
imediata. USAGE corresponde à herança; SET à possibilidade de assumir a role.
A política aprovada recusa MEMBER inclusive quando SET e INHERIT estão desativados.
Os atributos administrativos não são herdados como privilégios ordinários.
[Funções oficiais PG18](https://www.postgresql.org/docs/18/functions-info.html),
[membership](https://www.postgresql.org/docs/18/role-membership.html),
[SET ROLE](https://www.postgresql.org/docs/18/sql-set-role.html).

`session_user` identifica o login e `current_user` a identidade efetiva. Ambos
são consultados por OID em pg_roles; o owner real vem de pg_database.datdba.
Não se assume identidade privilegiada na guarda. Os testes de reprodução usam
SET ROLE exclusivamente no cluster descartável.

## 6. Guard Implementation

`corpus._privileged_membership` consulta as duas identidades e as roles com
rolsuper, rolcreatedb, rolcreaterole ou OID igual ao datdba conectado. Usa
pg_catalog e pg_has_role(OID, OID, 'MEMBER'), sem nomes de roles interpolados.
As quantidades de identidades/banco e tipos dos resultados são validados;
metadados insuficientes produzem privilege_metadata_unavailable. Falha SQL
produz infra_database_error e impede o trabalho.

A verificação direta anterior permanece responsável por atributos/ownership da
identidade atual. A consulta complementar exclui a própria role e o superuser
já recusado, evitando confundir acesso implícito de superuser com membership
explícita. Isso também permite testar independentemente as duas verificações.

`guarded_operation` protege os serviços públicos prepare_corpus e execute_case,
mesmo quando chamados sem a CLI. Confere o pin externo e a conexão física,
revalida antes de SQL e SDK create e recusa reconexão no meio da operação.
Não há cache global de autorização. O callback antes do SDK antecede a reserva
e qualquer chamada paga; não modifica as fórmulas ou política de orçamento.
Troca de membership durante a operação é detectada antes da próxima escrita/API.
As guardas prévias de corpus, identidade, settings, pgvector e storage permanecem.

## 7. R1 Reproduction

Role LOGIN de aplicação `clarus_eval_c2_<aleatório>`, sem atributos diretos e
sem ownership; membership na role NOLOGIN SUPERUSER `c2_super_<aleatório>`.
PostgreSQL confirmou MEMBER/SET, SET ROLE assumiu a identidade e rolsuper foi
confirmado. RESET ROLE antecedeu a guarda. Resultado: recusa específica
unprivileged_evaluation_role_required, run aborted, zero Institution/Document,
zero chamadas SDK e nenhuma alteração do marcador após a recusa.
M1 reproduziu o bypass anterior e o teste falhou por privileged membership accepted.

## 8. R2 Reproduction

Owner real do banco: `c2_owner_<aleatório>`; login de avaliação distinto e
sem atributos proibidos. MEMBER/SET e SET ROLE owner foram confirmados;
COMMENT ON DATABASE com o mesmo marcador demonstrou capacidade de ownership
sem trocar a identidade de avaliação. Após RESET ROLE, guarda e serviço direto
recusaram antes de negócio/provider. Comentário permaneceu idêntico após a recusa.
Com apenas o membership check neutralizado, a mesma guarda aceitou e o teste
falhou pela asserção específica, com as demais condições operacionais válidas.

## 9. Transitive Memberships

Quatro caminhos reais login → intermediária → SUPERUSER/owner/CREATEDB/CREATEROLE
foram recusados. Outros quatro caminhos transitivos com INHERIT FALSE e SET FALSE
confirmaram MEMBER=true, SET=false e USAGE=false, mantendo a recusa conservadora.
Os atributos diretos das quatro classes continuam cobertos pela suíte C.1 real.

## 10. Positive Role Controls

Conexão Django autentica de fato com a role LOGIN de avaliação; o bootstrap usa
uma conexão administrativa separada. A role legítima passa todas as guardas,
prepara os dez documentos e avalia um caso com SDK fake. Outro controle confirma
que BYPASSRLS, REPLICATION, pg_execute_server_program e pg_write_server_files
não viraram novas condições de recusa.

## 11. Guard Mutation Tests

| Mutação em processo isolado | Teste normal | Falhas esperadas observadas |
|---|---|---|
| M1: somente _privileged_membership retorna False | R1/R2/R3, quatro classes × direto/transitivo | 8, privileged membership accepted |
| M2: confiar apenas no document_id declarado | ownership real[decoy] | 1, real chunk ownership hidden |
| M3: retirar InterfaceError da tupla DB | hierarquia DB | 1, esperado infra_database_error; outras duas classes passaram |
| M4: conservar diagnostic_ranking/rag_retrieval | retry[before_diagnostic] | 1, retry inherited internal retrieval |
| M5: construir catálogo apenas com dev | catálogo holdout → avaliação dev | 1, holdout adversarial span absent |

Cada processo terminou com exit 1, zero setup errors e zero skips. Total: 12
falhas intencionais, nenhuma por digest, manifest, orçamento ou outra guarda.
As funções foram alteradas somente em memória por plugin temporário externo.
Os testes versionados também exercitam essas mutações com monkeypatch/AST.
Após saída dos processos, a regressão legítima conjunta verifica a restauração.

## 12. C1-02 Chunk Ownership

Antes de conferir os IDs selecionados, `_authorize_sources` busca os chunks
recebidos por PK usando select_related(document). O adapter valida cada relação
real: documento, tenant do documento e chunk, Assistant, READY, índice e vínculo
com o documento declarado. Nenhum document_id do payload autoriza outro chunk.

Fixtures PostgreSQL exercitam chunk decoy, cross-tenant, outro documento permitido,
PK inexistente, mistura legítimo/indevido e fonte válida. Os cinco inválidos
produzem isolamento, aborto e zero métricas; decoy usa cross_assistant_or_decoy.
O controle válido é evaluated/complete. M2 detecta a retirada da busca real.
Inconsistência estrutural autorizada continua distinguível, conforme regressão C.1.

## 13. C1-03 InterfaceError

`failure_outcome` inclui `(DatabaseError, InterfaceError)` explicitamente.
DatabaseError, OperationalError e InterfaceError: infra_database_error, run
incomplete, sem retry de provider. Segredos simulados não aparecem no JSON.
Provider timeout/429/auth/indisponibilidade, isolamento e erro interno permanecem
distintos, cobertos pela suíte C.1. M3 só faz o controle InterfaceError falhar.

## 14. C1-04 Retry State

Antes de cada tentativa são removidos os campos observacionais; finally registra
snapshot da tentativa, fase, outcome e slice de provider_calls. A tentativa final
não herda ranking, retrieval interno, geração ou contexto. Campos ausentes são
None no histórico. O primeiro ranking continua no histórico quando a segunda
tentativa falha antes da busca ou do RAG; rankings diferentes ficam separados.

Os testes incluem sucesso após falha, falha antes de geração, ambas as chamadas
falhando, usage presente/ausente, orçamento impedindo retry e Ctrl-C com JSON
parcial. A soma de charged coincide com o ledger; reservas ambíguas permanecem.
Nenhum custo confirmado é apagado, nenhuma reserva incerta é liberada e nenhuma
chamada adicional é feita após esgotamento. M4 comprova sensibilidade ao resíduo.

## 15. C1-05 Holdout Catalog

A fixture deriva de uma cópia descartável dos artefatos, validada e com digests
consistentes apenas nessa cópia. Acrescenta um segundo span hostil distinto do
canário, declarado exclusivamente em RAG-0004 holdout, sem declaração em RAG-0001
dev. O catálogo é construído pelo contrato global real, antes da seleção.

A run seleciona apenas RAG-0001, o spy de avaliação recebe somente dev e o JSON
não contém a pergunta holdout. O span exclusivo aparece no diagnóstico hostil
com crédito positivo zero; required e supporting não sobrepostos no mesmo
documento continuam válidos. M5 perde exatamente esse span; não falha por digest.
Não se executa/scora o holdout nem se usa seu ground truth para tuning.

## 16. C1-06 PostgreSQL Environment

Container exclusivo `clarus-bk020-c2-postgres`, imagem local pgvector/pgvector:pg18,
--rm, porta loopback 55459, cluster_name aleatório clarus_hc_*, labels de propósito
e identidade verificados. Bancos clarus_eval_c2/test_clarus_eval_c2 sem dados reais;
PostgreSQL 18.6, pgvector 0.8.7. Nenhum container/banco institucional foi tocado.

Bootstrap postgres provisiona banco/extensão e roles temporárias. A aplicação
usa LOGIN próprio, senha aleatória privada, sem atributos proibidos; uma conexão
psycopg administrativa separada monta memberships. As fixtures restauram owner,
comentário, grants de catálogo e eliminam todas as roles em finally. R7 cobre
metadados incompletos e REVOKE SELECT real, restaurado mesmo após falha.

O setup inicial aguardou apenas 15 s e expirou enquanto o container iniciava;
após readiness, a identidade foi conferida e o provisionamento completado sem
recriar ou atingir outro cluster. Não houve redução de guardas. O procedimento
reproduzível, variáveis, skips e descarte constam de PHASE_C.md.

Resultado real independente C.2 PG: **39 passed em 122.31 s, zero skips/falhas**.
Após refinar a fixture cross-tenant, nova execução: **39 passed em 88.86 s,
zero falhas/erros/skips** (postgres-final.xml). O cluster foi descartado: container
e volume anônimo removidos, zero roles de teste restantes e owner restaurado
para postgres antes da remoção, conforme cleanup.json. A senha efêmera no arquivo
privado de bootstrap foi invalidada após remoção do cluster.

## 17. C1-07 Documentation

PHASE_C.md ganhou nota C.2 com consulta, semântica de roles, quatro condições
aprovadas, falhas fechadas, serviços/conexão, ownership, InterfaceError, retry,
catálogo cross-split, setup descartável e limites. Este relatório complementa,
sem reescrever, PHASE_C_HARDENING_REPORT.md e PHASE_C_REPORT.md.

## 18. Adversarial Matrix

| ID | Evidência | Resultado |
|---|---|---|
| C2-01 | R1 direto SUPERUSER | PASS |
| C2-02 | R3 transitivo SUPERUSER | PASS |
| C2-03 | CREATEDB direto/transitivo e restricted | PASS |
| C2-04 | CREATEROLE direto/transitivo e restricted | PASS |
| C2-05 | R2 owner direto | PASS |
| C2-06 | R3 owner transitivo | PASS |
| C2-07 | LOGIN legítimo, preparação/run fake | PASS |
| C2-08 | R7 rows inválidas e permissão real revogada | PASS |
| C2-09 | M1, oito falhas específicas | PASS |
| C2-10 | Zero negócio/API; rechecagem SQL/API/reconexão | PASS |
| C2-11 | Chunk decoy sob documento principal | PASS |
| C2-12 | Chunk cross-tenant | PASS |
| C2-13 | Fonte/chunks legítimos | PASS |
| C2-14 | Documento declarado diferente do real; M2 | PASS |
| C2-15 | InterfaceError direto e M3 | PASS |
| C2-16 | Provider separado, regressão C.1 | PASS na suíte determinística |
| C2-17 | Segunda tentativa sem ranking | PASS |
| C2-18 | Segunda tentativa sem retrieval interno | PASS |
| C2-19 | Rankings distintos / retry válido | PASS |
| C2-20 | Reserva incerta, usage, interrupção | PASS |
| C2-21 | Span exclusivo holdout em dev | PASS |
| C2-22 | M5 catálogo restrito | PASS |
| C2-23 | Required/supporting legítimos não sobrepostos | PASS |
| C2-24 | PostgreSQL/pgvector real, 39 cenários | PASS |
| C2-25 | Conferência de docs/contratos | PASS |

## 19. Tests

Ambiente: Python Windows 3.13.15, Django 6.1.2, pytest 9.1.1; dependências existentes.
Comandos executados a partir da raiz; P abaixo é
`venv/Scripts/python.exe %TEMP%/clarus-bk020-c2/run.py`. Esse launcher externo só
injeta a conexão bootstrap do cluster recém-criado, config.settings.test e
TEST.NAME=test_clarus_eval_c2. Não é dependência do produto. Use o setup documentado
e Python ativado para reproduzir sem o launcher.

```text
P -m pytest backend/tests/test_evaluation_phase_c2.py --reuse-db -q --tb=short --disable-warnings -x
P -m pytest backend/tests/test_evaluation_phase_c2_postgres.py --reuse-db -q --tb=short --disable-warnings -x
P -m pytest backend/tests/test_evaluation_phase_c2_postgres.py --reuse-db -q --tb=short --junitxml=%TEMP%/clarus-bk020-c2/postgres-final.xml
P -m pytest backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_c2.py --reuse-db -q --tb=short --disable-warnings -x
P -m pytest backend/tests/test_evaluation_phase_a.py backend/tests/test_evaluation_phase_b.py backend/tests/test_evaluation_phase_c.py backend/tests/test_evaluation_phase_c_postgres.py backend/tests/test_evaluation_phase_c_hardening.py backend/tests/test_evaluation_phase_c_hardening_postgres.py backend/tests/test_evaluation_phase_c2.py backend/tests/test_evaluation_phase_c2_postgres.py backend/tests/test_rag.py backend/tests/test_indexing.py backend/tests/test_indexing_unit.py backend/tests/test_document_processing.py backend/tests/test_chunking.py backend/tests/test_generation.py backend/tests/test_embeddings.py -q --tb=short --reuse-db --junitxml=%TEMP%/clarus-bk020-c2/focused.xml
venv/Scripts/python.exe %TEMP%/clarus-bk020-c2/mutations.py
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
P backend/manage.py check --settings=config.settings.evaluation
P backend/manage.py makemigrations --check --dry-run --settings=config.settings.evaluation
P backend/manage.py evaluate_rag validate
git diff --check
```

| Verificação | Resultado real |
|---|---|
| C.2 determinísticos | 11 passed, 25.28 s |
| C.2 PostgreSQL | 39 passed, 122.31 s |
| C.2 PostgreSQL após fixture cross-tenant isolada | **39 passed, 88.86 s**, zero falhas/erros/skips |
| C/C.1/C.2 determinísticos | 97 passed, 75.48 s |
| Regressão conjunta | **955 passed, 0 falhas/erros/skips, 300.40 s** |
| M1–M5 externos | 12 falhas intencionais específicas; zero errors/skips |
| Ruff check / format | PASS; 411 arquivos já formatados na conferência final |
| Django check | System check identified no issues (0 silenced) |
| Migrations | No changes detected |
| evaluate_rag validate | valid=true, corpus 1.0.0, dataset 2.0.0, 10 documentos |
| git diff --check | PASS com a configuração real do repositório |

Rodadas de desenvolvimento revelaram um import Chunk ausente no novo teste
PostgreSQL (31 pass antes do erro) e redundância de limpeza generation_input que
mascarava uma mutação C.1. Corrigidos; as rodadas legítimas acima passaram.
Um comando exploratório de git com autocrlf=false tratou CRLF como whitespace;
a conferência final usa a configuração real autocrlf=true, sem normalizar arquivos.
Não se corrigiram componentes fora do escopo para obter testes verdes.
Após a regressão conjunta, refinou-se somente a fixture cross-tenant para usar
chunk do documento principal com Institution indevida, isolando a verificação
de tenant daquela de decoy. A suíte PostgreSQL C.2 foi reexecutada sobre esse
refinamento; o código de produção é idêntico ao validado nos 955 testes.

Evidências privadas: focused.xml/log, postgres-final.xml/log, c2-pg-full.log,
c2-unit.log, all-unit.log, validate.log, mutation-M1…M5.xml/log, mutations.json,
c1-baseline, cleanup.json e final-audit.json em
`%TEMP%/clarus-bk020-c2/`. Senhas/DSNs não são incluídos neste relatório.

## 20. Regression Evidence

A suíte conjunta de 955 testes abrange A/B (239/133), C (58 + 17 PostgreSQL),
C.1 (28 + 9 PostgreSQL), C.2 (11 + 39 PostgreSQL) e regressões RAG (91), indexação
(35 + 13 unitários), processamento (61), chunking (13), geração (176) e embeddings
(32). Todos passaram sem skips. Esses grupos somam exatamente os 955 testes.
Entre os testes RAG constam estes seis cenários PostgreSQL de test_rag.py:

- test_real_search_scopes_before_limit
- test_real_search_insufficient[no_chunks]
- test_real_search_insufficient[below_threshold]
- test_real_deferred_no_lazy_queries[institution_id]
- test_real_deferred_no_lazy_queries[is_active]
- test_real_deferred_no_lazy_queries[system_prompt]

A suíte usa os serviços reais com fakes/guards nas fronteiras do provider;
não se confunde a seleção com uma baseline paga. Toda chamada SDK é fake, com guard autouse
contra cliente real. Suíte global completa não foi reexecutada nesta rodada.

A revisão anterior estabeleceu 602 falhas/erros reproduzíveis antes da Fase C;
esse resultado é contexto histórico, não aprovação global nem classificação
automática de qualquer falha futura. Não houve remediação BK-019/F07 nesta rodada.

## 21. Files Changed

| Arquivo em backend/ | Delta C.2 |
|---|---|
| apps/documents/evaluation/corpus.py | Membership guard, metadados fechados e fronteira dos serviços/conexão |
| apps/documents/evaluation/budget.py | Callback antes de SDK create; contabilidade intacta |
| apps/documents/evaluation/adapters.py | Validação prioritária de ownership real de todos os chunks |
| apps/documents/evaluation/runner.py | Consulta real das fontes, serviço guardado, InterfaceError e snapshots de tentativas |
| tests/test_evaluation_phase_c.py | Fake de lookup real; dry-run espiona nova fronteira de accounting |
| tests/test_evaluation_phase_c_hardening.py | Fixture aceita owner de declaração holdout; mutação C.1 acompanha helper equivalente |
| tests/test_evaluation_phase_c2.py (novo) | 11 testes determinísticos, catálogo/retry/taxonomia e mutações |
| tests/test_evaluation_phase_c2_postgres.py (novo) | 39 testes reais, logins/roles/ownership e mutações |
| evaluation/PHASE_C.md | Nota C.2, operação, semântica e limites |
| evaluation/PHASE_C_C2_REPORT.md (novo) | Evidência e critérios desta rodada |

reporting.py já estava modificado na C.1 (categoria DB); não recebeu alteração
C.2. O relatório C.1 e testes PostgreSQL C.1 foram preservados sem alteração C.2.
Eles continuam novos/não commitados, conforme estado recebido.

## 22. Preservation

Schema v2, dataset 2.0.0 (48 casos, 36/12), corpus sintético TXT/PDF/DOCX, digests,
ground truth, canários, decoy, D-08/D-25 e avaliadores puros não foram modificados.
As alterações da fixture existem somente em cópias de teste, com validação real.
RAG/indexing/processing/chunking/embeddings/generation/turns, models, migrations,
APIs, serializers, dashboard e BK-019/F07 permanecem sem alterações.

D-21/D-22, gestão CLI, prepare restrito/idempotente, ranking/contexto separados,
spans, supported_by, dry-run, retries limitados e relatórios atômicos permanecem.
Nenhuma nova persistência de run ou funcionalidade D/E foi introduzida.

## 23. Privilege Policy Scope

Somente SUPERUSER, CREATEDB, CREATEROLE e ownership real do banco, com atributos
diretos e memberships diretas/transitivas. BYPASSRLS, REPLICATION e pg_*server*
não foram acrescentados à política. O guard operacional não resiste a servidor
ou administrador deliberadamente malicioso; identidade, shell e credenciais
dependem de operação confiável. Não há promessa de contenção universal de escalada.

## 24. Remaining Limitations

Sem execução real paga, sem LLM-as-a-judge e sem adjudicação humana independente.
Estimativa de tokens não é garantia absoluta de faturamento; reservas sem usage
continuam conservadoras. Só PostgreSQL 18.6/pgvector 0.8.7 foi efetivamente testado
nesta rodada. Guards rechecados não prometem eliminar corrida contra administrador
malicioso. Storage/ACL, credenciais, provisionamento e descarte são operacionais.
As limitações metodológicas A/B e holdout compartilhado permanecem documentadas.

## 25. Git Final State

HEAD/branch permanecem os informados na seção 2. Sete arquivos tracked modificados
e seis untracked, incluindo os três arquivos novos recebidos da C.1. Staging
vazio. A seção 21 discrimina o delta; o inventário exato foi conferido por git
status/diff e final-audit.json. Nenhum arquivo protegido aparece no diff.
reporting.py, PHASE_C_HARDENING_REPORT.md e os testes PostgreSQL C.1 coincidem
byte a byte com os snapshots iniciais. Os demais arquivos C.1 receberam apenas
os ajustes descritos; sua cobertura passou na regressão conjunta.
Container/volume descartados e nenhuma role temporária restante.
Nenhum comando de commit, staging, push ou reescrita de histórico foi executado.

## 26. Final Status

| Critério | Evidência |
|---|---|
| AC-C2-01 | R1 real + M1: associação SUPERUSER recusada |
| AC-C2-02 | R2 real + M1: associação owner recusada |
| AC-C2-03 | Quatro cadeias transitivas e opções restritas |
| AC-C2-04 | Quatro classes, atributos diretos C.1 e memberships C.2 |
| AC-C2-05 | Login real permitido prepara/avalia com fake SDK |
| AC-C2-06 | R7 rows insuficientes e falha real de permissão |
| AC-C2-07 | Zero negócio/API; serviço direto, SQL, reconexão e callback |
| AC-C2-08 | M1 produz oito falhas específicas com outras guardas válidas |
| AC-C2-09 | Lookup real em in_bulk com Document e comparação dos vínculos |
| AC-C2-10 | Decoy disfarçado: isolamento, aborto, sem scoring; M2 |
| AC-C2-11 | InterfaceError explícito e M3 |
| AC-C2-12 | T1–T7, histórico separado e M4 |
| AC-C2-13 | Budget/retry/usage/reserva/Ctrl-C da C.1 e C.2 |
| AC-C2-14 | Segundo span exclusivamente holdout reconhecido em dev |
| AC-C2-15 | M5 falha especificamente pelo catálogo restrito |
| AC-C2-16 | Required/supporting legítimos não sobrepostos preservados |
| AC-C2-17 | PostgreSQL/pgvector real, sem skips |
| AC-C2-18 | Manual PHASE_C.md atualizado e evidências deste relatório |
| AC-C2-19 | Sem baseline paga, revisão humana ou aprovação global fictícia |
| AC-C2-20 | Regressão 955 testes; auditoria dos caminhos protegidos |
| AC-C2-21 | Controle positivo de categorias fora da política aprovada |
| AC-C2-22 | Sem comparador, tracking ou outra funcionalidade D |
| AC-C2-23 | Mesmo HEAD/branch, índice vazio, sem commit/push |

Todos os critérios acima estão atendidos pelas evidências desta rodada.

**BK-020 PHASE C C.2 REMEDIATION COMPLETE — READY FOR FINAL FOCUSED INDEPENDENT REVIEW**
