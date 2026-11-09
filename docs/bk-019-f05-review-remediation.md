# BK-019-F05 — remediação após CHANGES REQUIRED

## 1. Executive Summary

R1 reproduzida e corrigida prospectivamente; R3 deduplicado; R4 ampliado e
mutações equivalentes executadas; R5 demonstrado e protegido por migrations
aditivas. R2 continua **PENDENTE DE DECISÃO DE PRODUTO**, com comportamento
restritivo preservado, sem alegar autorização histórica. Gates desativados.
Verificações finais e veredito em 19/23. Este relatório é evidência de implementação,
não aprovação independente nem certificação semântica.

## 2. Repository Baseline

Branch `feat/bk-019-product-analytcs`; HEAD inicial
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. 48 arquivos pendentes: 28 modificados,
20 untracked, nenhum staged. Todos eram F05; não identificadas alterações alheias.
Executados status --short, diff --stat, diff --name-status, ls-files --others e
log -1 antes de editar. Cópias byte a byte e SHA256 dos 48 arquivos foram salvas
em Temp/clarus-f05-remediation-baseline; nenhum reset/clean/restore/checkout.

Buscas no repositório, docs, testes e artefatos locais F05 não localizaram a revisão
Claude completa/reprodução ou definições originais M3/M6/M13/M14. Reconstrução
baseada no prompt e código efetivo. Não se afirma inspeção de artefato indisponível.

## 3. Findings Matrix

| Finding | Severidade | Defeito/evidência | Correção/testes | Status |
|---|---|---|---|---|
| R1 | HIGH | World B perde novembro/dezembro e grava releases; A preserva | Isolamento NULL, fora-W sem marca, preparação independente, fronteira conservadora; ciclo real e rejeição sem orçamento | Corrigido; evidência abaixo |
| R2 | MEDIUM | Revisão técnica diferente oculta T já publicado mesmo com digest igual | Cinco testes distinguem revisão técnica, domínio, classificador, revogação e evidência desconhecida | Pendente produto; restrição preservada |
| R3 | MEDIUM | Mesmo texto com IDs distintos infla suporte | Chave canônica global, erro antes de previsões/estatísticas, CLI e shards unidos | Corrigido |
| R4 | Cobertura | Gates não eram isolados; faltavam testes reais | κ único erro, evidência humana única ausência, captura real incompatível, persistência monotônica; mutações equivalentes | Corrigido |
| R5 | Hardening | TRUNCATE/bulk/owner NULL burlavam proteções | Reprodução direta 7 failed; SQL CHECK/guards/teardown explícito; 0013 | Corrigido nos bypasses demonstrados |

## 4. R1 Pre-fix Reproduction

Executado antes da correção no PostgreSQL/pgvector dedicado:

    P -m pytest backend/tests/test_f05_review_remediation.py --reuse-db -q --tb=short -o junit_family=xunit1 --junitxml=TEMP/clarus-f05-r1-prefix.xml

**1 passed / 1 failed, 6.02 s**. Ambos os mundos percorrem outubro, novembro e
dezembro com configuração, calendário, políticas, mecanismo e ruído zero de teste
iguais. Mundo A publicou [0,0,60,0,0] em todas as coortes. Mundo B publicou outubro
corretamente, depois perdeu as marcas de novembro e dezembro e gravou [0,0,0,0,0]
com três releases cobradas. Teste não interrompeu na primeira perda: registrou
ambas. Nenhuma release trimestral foi inventada.

Artefatos: `bk-019-f05-r1-prefix.txt` e `bk-019-f05-r1-worlds.json`.

## 5. R1 Root Cause

F05 passou a separar consumidores, mas mark_deadline herdava SEMPRE o prazo do
scope NULL do mesmo evento. Captura ainda classificava/persistia quando
cohort_metadata devolvia {} (fora de W). Após publicar outubro em 09/11, um evento
fora-W em 10/11 criava NULL novembro com prazo 09/12. O scope novembro/novembro
mantinha inicialmente 15/01; cleanup de 09/12 herdava NULL e o reduzia a 09/12,
apagando a contribuição elegível. Writer consultava somente marcas restantes e
public_deadline, que não refletia essa perda, e cobrava vetor vazio.

O ciclo se repetia: NULL dezembro expirava em 08/01 e apagava dezembro antes de
09/01. retention_owned_from sozinho não diferenciava responsabilidade legada
de novos scopes NULL nem certificava integridade de coortes já afetadas.

## 6. R1 Correction

mark_deadline só herda NULL para consumidor estritamente anterior a
retention_owned_from, ou histórico sem fronteira conhecida. Consumidores novos
não herdam responsabilidade de outro consumidor por coincidência de evento.
Prazos NULL e owned existentes permanecem intactos/monotônicos.

Captura sem cohort_metadata elegível retorna antes de classificador, prazo ou
marca: nenhum novo NULL fora de W. Histórico NULL permanece cleanup-only.
Teste adicional injeta compatibilidade NULL persistida pelo serviço real, limpa
legado e verifica contribuição moderna completa.

Digest operacional vincula também RETENTION_PROTOCOL_VERSION. Workers antigos
não podem aceitar o novo histórico apenas por compartilhar CAPTURE_REVISION;
falham antes da classificação. O digest semântico do classificador permanece
idêntico. Caso de domínio e caso de protocolo são testados separadamente.

## 7. R1 Persistent Integrity

Sobrevivência de linhas não prova completude. 0012 estabelece nova fronteira
global retention_integrity_from, independente de dados. Scopes antigos recebem
prepared_at=NULL, sem certificar ou reconstruir histórico. Coortes anteriores à
fronteira ficam uniformemente indisponíveis.

Operador deve preparar os dois scopes possíveis, inclusive vazios, antes da
coorte iniciar, usando **o serviço/tabela existentes**:

    P backend/manage.py prepare_thematic_retention --institution ID --cohort YYYY-MM

Comando exige tempo atual operacional estritamente anterior ao início UTC,
fronteira autorizada e configuração viável. Não aceita timestamp nem promove
scope antigo não preparado. Locks Institution/global; transação única; retry
não amplia prazo. Preparação não autoriza domínio, captura ou publicação.

Captura exige dono preparado. Writer verifica ambos os prazos preparados e
public_deadline antes de inputs/ruído, e revalida na transação. Se fonte expirou,
preparação falta ou histórico não é confiável, não há vetor publicado, snapshot
ou cobrança; diagnóstico interno orienta preparação prospectiva, sem restauração.
Teste limpa marca após shortening operacional independente e rejeita publicação
com/sem dados privados, sem chamar protect_vector. Exceção posterior continua
rollback atômico de prazos/release/snapshot.

## 8. R1 N1 Compatibility

Scopes preparados existem por ação operacional antes de qualquer contribuição,
mesmo em instituições sem tráfego. Público consulta apenas esses registros,
calendário, epoch, políticas/cobertura e releases. Não usa sobrevivência/count de
marks, failure ou Conversation para disponibilidade. Falta de preparação após
início é permanente, não um período aguardando consolidação.

A faixa histórica insegura é excluída uniformemente pela nova fronteira, não por
achar uma marca perdida. GET/HEAD preservam status, conteúdo e schema e não
escrevem. Testes com/sem marca e com diagnóstico privado preservam o payload
inteiro e headers/status existentes. API temática continua fechada; não há campo,
timestamp, botão, erro HTTP específico ou frontend novo para falha privada.

Garantia é custódia operacional dos dados capturados sob esses pré-requisitos;
não afirma classificar toda interação nem substitui a arquitetura N1 de falhas
individuais contidas. DBA capaz de desabilitar triggers/DDL está fora dessa garantia.

## 9. Three-Cohort Results

Após a correção, mundos A/B publicam:

| Consumidor | Publicação UTC | Vetor persistido sob ruído zero de teste | Cobranças acumuladas |
|---|---|---|---|
| Outubro/2026 | 09/11/2026 | [0,0,60,0,0] | 1 |
| Novembro/2026 | 09/12/2026 | [0,0,60,0,0] | 2 |
| Dezembro/2026 | 09/01/2027 | [0,0,60,0,0] | 3 |

Mundo B agora não cria marca/scope fora-W; compatibilidade NULL preexistente também
é testada separadamente. Limpeza real ocorre antes de cada publicação. Registro
inclui mês do evento/consumidor, W, epoch, deadline NULL/owned, sobrevivência,
vetor antes de ruído, vetor persistido, release, charge_ratio e contagem de cobranças. Calendários 28/29/30/31, UTC, borda W,
instante antes de elegibilidade, atraso, retry e concorrência continuam cobertos.
Mecanismo/ruído de produção não mudaram.

## 10. R2 Historical Compatibility

Testes confirmam que CAPTURE_REVISION técnico diferente continua ocultando T
histórico. Históricos materiais de domínio/classificador alterados, revogados ou
com evidência desconhecida também permanecem bloqueados. Snapshot compatível
antes da mudança continua legível, inclusive após expurgo, conforme teste existente.
Leitura não altera payload, ledger ou snapshot e não sorteia.

Não foi removido o check de revisão: não há política aprovada autorizando essa
compatibilidade nem envelope histórico suficiente para presumir autorização.
Alternativas mínimas: (1) manter restrição atual; (2) após decisão, vincular
metadados imutáveis da publicação e matriz explícita de compatibilidade/revogação,
permitindo mudança técnica com digest material compatível e sem revogação.
Evidência desconhecida sempre falha fechado. Nenhuma alternativa é aprovada aqui.

## 11. R3 Corpus Integrity

question_key usa normalize: NFKD, casefold, remoção somente dos acentos portugueses
documentados, whitespace colapsado/trim e uma única pontuação terminal opcional
`?` ou `.`. Mantém caracteres ocultos/contexto; não aproxima paráfrases. A unicidade é
global no corpus, inclusive estratos/rótulos diferentes. Erro lista apenas IDs.

validate_corpus rejeita antes de prever/calcular métricas; CLI não escreve relatório
inválido. Shards pertencentes a uma avaliação devem ser unidos e validados juntos.
Dois humanos rotulam campos da mesma linha, sem duplicar suporte. Piloto v2 remove
uma variação equivalente: 36 perguntas únicas, 20 positivas/16 unknown.

Dedup textual não prova independência amostral/humana, representatividade ou
falta de contaminação/paráfrases. Não certifica classificador.

## 12. R4 Tests

- κ único failing gate: 60 positivos únicos/categoria, 299 sensíveis e 149 ambíguos;
  demais critérios numéricos/digests/estrutura passam; κ definido <.8 rejeita.
- Evidência humana única ausência: métricas e κ=1 passam; envelope compatível;
  attestation ausente rejeita explicitamente. Fixture estrutural sintética não
  é evidência humana nem é instalada em DomainPolicy.
- Digest: captura real com domínio modificado rejeita antes do classifier,
  sem mark/positivo e sem modificar intervalos operacionais.
- Prazo estrito: cálculo real, retries, threads PostgreSQL, cleanup e recaptura
  não ampliam/reactivam prazo. Teste independente desliga somente o trigger de
  monotonicidade no schema test_* para provar a proteção da aplicação.

## 13. Mutation Results

**Definições originais indisponíveis. Executadas equivalentes documentadas**, em
cópia completa dos sources atuais e DB test_clarus_f05_mutation_verification,
separado da working tree e do banco principal de testes. Nenhuma mutação ficou
nos sources originais.

| Equivalente | Alteração | Detecção |
|---|---|---|
| M3 | Retirar agreement_pass da decisão | KILLED pelo teste de κ único erro |
| M6 | Retirar independent_structure | KILLED pelo teste de evidência humana ausente |
| M13 | Ignorar configuration_digest em matches_runtime | KILLED por classifier indevidamente invocado |
| M14 DB | Tentar salvar prazo calculado maior | KILLED por IntegrityError do trigger |
| M14 aplicação | Mesma mutação, trigger suspenso explicitamente no test_* | KILLED pela asserção do prazo persistido |

Não se confunde proteção do DB com validação da aplicação. JSON de evidência
contém locais, teste, falha, returncode, tipo de detecção e paths de logs.

## 14. R5 Database Hardening

Reprodução real antes de 0013: **7 failed, 18.01 s** nas expectativas de rejeição:
TRUNCATE de scopes/epoch/intervals/marks, categoria bulk, owner NULL prospectivo
e contexto de taxonomy/W incompatível. 0010 só protegia UPDATE/DELETE, não TRUNCATE;
owner FK opcional deixava bypass. Modelo Python sozinho não protege bulk/SQL.

0013 adiciona guards statement BEFORE TRUNCATE, CHECK de seis valores (cinco+
unknown), prepared_at imutável/válido e owner prospectivo preparado, tenant,
taxonomia 2/W=7/evento compatíveis. Scope continua intencionalmente compartilhado
entre versões/políticas para preservar teto de retenção; não inventa ownership
por política. CHECK NOT VALID preserva históricos inválidos sem legalizar novos
INSERT/UPDATE. Allowlist do histogram permanece defesa adicional.

DDL/DROP e reverse migration explícitos funcionam. Teardown test_* suspende guards
somente por helper DBA existente, restaurando-os em finally; não há GUC/flag de
bypass em aplicação. Role de produção não deve ser owner/ALTER; esta execução não
modifica permissões de produção. DBA pode remover proteções, como nas releases F04.

## 15. Privacy Preservation

Não alterados cohort_privacy, cohort_contributions, cohort_accounting, sampler,
H/F, cinco dimensões T, 60//k, L1=60, P2, W=7, composição, ledger, tombstones,
sem reset/refund/redraw. Rejeição ocorre antes de noise/release; estados públicos
não inspecionam eventos privados. Tenant/domain/Assistant e credenciais de canais
mantidos. Não houve OpenAI real ou certificação semântica independente.

## 16. Historical and Migration Compatibility

0010/0011 byte a byte preservadas. Novas: 0012 campos nullable + fronteira global;
0013 constraints/guards. Nenhum deadline/marca/release antigo reescrito, estendido,
recriado ou reassociado. Categoria antiga inválida preservada, não certificada.
Migração povoada de 0011 e reversão segura sem preparação são testadas; após uso
de prepared_at, reverse que descartaria a prova falha fechado ANTES de remover
seus guards, evitando rollback parcial com perda de proteção. V1 mantém deadlines
NULL e releases; períodos sem garantia nova permanecem indisponíveis uniformemente.
Só bancos descartáveis receberam migrations, nunca produção.

## 17. Files Changed

Os 48 arquivos iniciais foram preservados; 28 continuam byte a byte idênticos e
20 receberam deltas focados. Há 21 paths adicionais (incluindo testes antes limpos
e artefatos), totalizando 69 pendentes. Nenhum removido. Auditoria SHA256 por
arquivo em bk-019-f05-review-worktree.json. 0010/0011 continuam byte a byte iguais.

Deltas sobre arquivos F05 já pendentes:

- `backend/apps/conversations/knowledge_gap_retention.py`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/conversations/models.py`
- `backend/apps/institutions/cohort_reporting.py`
- `backend/tests/knowledge_gap_coverage_fixtures.py`
- `backend/tests/test_cohort_closure.py`
- `backend/tests/test_cohort_inputs.py`
- `backend/tests/test_knowledge_gaps.py`
- `backend/apps/conversations/knowledge_gap_configuration.py`
- `backend/apps/conversations/knowledge_gap_evaluation.py`
- `backend/tests/f05_fixtures.py`
- `backend/tests/f05_pilot.py`
- `backend/tests/fixtures/f05_administrative_development.json`
- `backend/tests/test_f05_contributions.py`
- `backend/tests/test_f05_evaluation.py`
- `backend/tests/test_f05_migrations.py`
- `backend/tests/test_f05_retention.py`
- `docs/bk-019-f05-development-report.json`
- `docs/bk-019-f05-evaluation.md`
- `docs/bk-019-f05-implementation-report.md`

Paths adicionais à baseline pendente:

- `backend/tests/analytics_db_owner.py`
- `backend/tests/conftest.py`
- `backend/tests/test_analytics_v4_concurrency.py`
- `backend/tests/test_institution_activity_analytics.py`
- `backend/tests/test_knowledge_gap_coverage_concurrency.py`
- `backend/tests/test_knowledge_gap_retention.py`
- `backend/tests/test_knowledge_gap_retention_concurrency.py`
- `backend/tests/test_n2_publication_security.py`
- `backend/apps/conversations/management/commands/prepare_thematic_retention.py`
- `backend/apps/conversations/migrations/0012_thematic_integrity_preparation.py`
- `backend/apps/conversations/migrations/0013_thematic_integrity_guards.py`
- `backend/tests/test_f05_review_database.py`
- `backend/tests/test_f05_review_evaluation.py`
- `backend/tests/test_f05_review_migrations.py`
- `backend/tests/test_f05_review_remediation.py`
- `docs/bk-019-f05-r1-prefix.txt`
- `docs/bk-019-f05-r1-worlds.json`
- `docs/bk-019-f05-r5-prefix.txt`
- `docs/bk-019-f05-review-mutations.json`
- `docs/bk-019-f05-review-remediation.md`
- `docs/bk-019-f05-review-worktree.json`


R1 altera retention/capture/configuration/reporting/models + comando/migration0012;
R2 apenas testes/docs; R3 evaluation/pilot/artefatos/testes; R4 testes/mutações;
R5 migration0013/model/harness DBA e fixtures válidas. Nenhum frontend ou mecanismo
F04 adicional foi alterado pela remediação. Sem mudanças alheias.

## 18. Tests Added or Updated

Novos módulos test_f05_review_remediation, review_evaluation, review_database e
review_migrations. Testes existentes de H01, T inputs/contribuição, coverage,
retenção/concorrência e segurança usam owners/turnos válidos; gates/rollback comparam
metadados preparados antes/depois. Fixtures inválidas intencionais são rejeitadas
pelo DB ou simuladas explicitamente como histórico por DBA de teste. Nenhuma
asserção de privacy/accounting/read-only foi relaxada para aceitar falha.

## 19. Verification

P = venv/Scripts/python.exe + launcher externo clarus-f04-run.py. PostgreSQL 18.6 /
pgvector 0.8.7 no container dedicado clarus-bk012-postgres, porta 55432. Sem SQLite,
PostgreSQL nativo, OpenAI real, migrations de produção ou alteração de containers.

| Execução | Resultado |
|---|---|
| R1 pré-fix | 1 passed, 1 failed; perda/cobrança confirmadas |
| R1/retention primeiro fix | 15 passed |
| R1/R2/R4/R5 integração | 20 passed |
| Avaliação R3/R4 | 11 passed (uma falha inicial de fixture corrigida) |
| R5 pré-guards | 7 failed por bypasses demonstrados |
| Focados ampliados iniciais | 685 passed, 29 failed; fixtures/queries históricas atualizadas |
| Reexecução dos 29 em base recriada | 28 passed, 1 falha de query após rollback parcial; corrigida |
| F05 completo focado antes do campo final de protocolo | 143 passed, 124.57 s |
| Mutações equivalentes finais | 5 execuções, todas KILLED; DB/aplicação separados |
| Backend completo inicial | 2367 passed, 4 failed, 1 skipped, 551.21 s; três expectativas fora-W e uma fixture sem turno original corrigidas |
| Preflight final em base recriada | 21 passed, 22.77 s (canais/concorrência/migrations) |
| Backend completo após correções de fixture, antes da versão de protocolo | 2371 passed, 1 skipped, 567.06 s |
| Worlds A/B finais: input antes de ruído, vetor persistido e cobrança | 2 passed, 9.59 s; cópia isolada e banco de mutações já restaurados |
| Aceite completo final, incluindo protocolo e base nova | **2372 passed, 1 skipped, 580.54 s** |
| Node completo | 219 passed |
| Chrome painel | 58 passed |
| Chrome Widget | PASS exit 0 |
| Chrome Feedback | 56 passed, exit 0 |
| Ruff check / format | Pass; 305 arquivos já formatados |
| pip check | No broken requirements |
| Django check | 0 issues |
| makemigrations --check --dry-run | No changes detected |
| OpenAPI --validate --fail-on-warn | Exit 0, sem warnings |
| git diff --check | Exit 0 |

Comandos principais executados:

```bash
P -m pytest backend/tests/test_f05* --reuse-db -q --tb=short
P -m pytest backend/tests/test_f05* backend/tests/test_cohort* backend/tests/test_knowledge_gap* backend/tests/test_n2* backend/tests/test_analytics_f01.py --reuse-db -q --tb=short
P -m pytest backend/tests/test_f05* backend/tests/test_cohort* backend/tests/test_knowledge_gap* backend/tests/test_n2* backend/tests/test_analytics_f01.py --lf --create-db --reuse-db -q --tb=short
P -m pytest -m '' --reuse-db -q --tb=short -rs
P_ACCEPTANCE -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
node.exe --test backend/tests/js/*.test.mjs
node.exe backend/tests/js/panel-browser-smoke.mjs
node.exe backend/tests/js/widget-browser-smoke.mjs
node.exe backend/tests/js/feedback-browser-smoke.mjs
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe -m pip check
P backend/manage.py check
P backend/manage.py makemigrations --check --dry-run
P backend/manage.py spectacular --file TEMP/clarus-f05-review-openapi.yaml --validate --fail-on-warn
git diff --check
```

TEMP representa Windows LocalAppData/Temp. Logs desta rodada têm prefixo
clarus-f05-review-*. A tentativa com glob test_n1* inexistente não coletou testes;
foi corrigida, não contabilizada como aprovação. N1 está nos testes knowledge_gap.
P_ACCEPTANCE é cópia do launcher com DB exclusiva clarus_f05_acceptance
(pytest: test_clarus_f05_acceptance), no MESMO container dedicado pgvector.
Não toca na base da suíte concorrente ou em produção. Mutações usam outra base
descartável, test_clarus_f05_mutation_verification. Nenhum teste simultâneo partilha
schema de negócio com outra suíte.

Execuções são distintas de inspeção: documentos antigos/revisão matemática F04
foram inspecionados, não constituem nova prova/certificação. Corpus sintético,
rotinas estatísticas e revisão humana real são evidências distintas. Nenhum humano
independente rotulou corpus nesta execução. O único skip das rodadas completas é
CLARUS_INTEGRATION_BROKER_URL não configurado; não se substituiu Redis silenciosamente. Sem teste de screen reader/SMTP externo.

## 20. Git State

HEAD final a21b151c2270541f89b4d6dee461eae74ef1fba8, idêntico ao inicial.
48 pendentes iniciais / 69 finais; todos os 48 paths preservados, 28 SHA256 intactos.
Nada foi descartado; deltas e paths adicionais documentados em 17.
Nada staged/committed; sem branch switch, merge/rebase, push ou PR. Arquivos
originais preservados via manifest SHA256, não apenas contagem. Nenhuma remoção.

## 21. Production Gates

ACTIVITY_RELEASE_APPROVED=False; THEMES_RELEASE_APPROVED=False;
THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED=False; THEMES_PRODUCT_PRIVACY_APPROVED=False;
COHORT_RELEASE_APPROVED=False; THEMATIC_COHORT_COVERAGE_APPROVED=False.
Flags de captura/activity/themes/cohort continuam False; profiles None;
DOMAIN_POLICIES=(). Sem segredo/perfil/certificação/aprovador de produção criado.
Comando de preparação não altera qualquer desses gates.

## 22. Remaining Decisions

- **R2: política histórica entre revisões técnicas ainda não aprovada.** Restrição
  atual preservada; não se afirma R2 autorizado/resolvido como política.
- Revisão independente da remediação, migrations e novo preparo operacional.
- Evidência humana independente, domínio real, aprovador e certificação legítima.
- Preparação antes da próxima coorte completa, transições e cobertura atestadas.
- Dependências F06–F08 e autorização final de publicação, ainda separadas.

D-01–D-04 continuam aprovadas, não são pendências. Dados expirados não podem ser
recuperados. Histórico bloqueado não foi reconstruído. Nenhum residual foi aceito
silenciosamente. Ausência de autorização R2 não levou a relaxamento dos gates.

## 23. Final Status

**F05 REMEDIATION COMPLETE WITH NOTES — INDEPENDENT RE-REVIEW REQUIRED**

R1 reproduzido antes da correção e fechado prospectivamente, com perdas históricas
bloqueadas uniformemente e sem recuperação. Três coortes A/B verificadas, vetor
pré-ruído/persistido e cobranças auditados; sem gasto em rejeição. R3/R4 corrigidos,
R5 endurecido nos bypasses demonstrados; suíte final 2372 passed/1 skipped.

Notas explícitas: R2 continua decisão de produto NÃO APROVADA, com restrição
preservada; integração Redis não executada por ausência do broker; certificação
humana real NÃO REALIZADA. Gates continuam desativados. Preparação operacional
prospectiva é requisito novo e deve integrar o plano de implantação revisado.
Este veredito é evidência Codex, não aprovação do Claude nem autorização de produção.
