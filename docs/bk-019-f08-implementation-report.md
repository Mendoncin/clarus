# BK-019-F08 — relatório para revisão independente

## 1. Executive Summary

**F08 TECHNICAL IMPLEMENTATION COMPLETE — READY FOR INDEPENDENT REVIEW**

D-N1(a) implementada: v5 canônica, painel v5, v4 exclusivamente histórica e
writers v4 retirados incondicionalmente. E2E real nos três canais, histórico e
T fechado; governança e documentação consolidadas. Nenhuma produção existe.
A revisão independente final do Claude Code **está pendente**. Este relatório
não declara BK-019 tecnicamente encerrado com aprovação independente nem Analytics
autorizado operacionalmente.

## 2. Git Baseline

Branch `feat/bk-019-product-analytcs`; HEAD
`bfe9009349ce3dd815c8006e7db37f8e15c08ff7`. Árvore e index inicialmente limpos;
54 commits locais à frente de main; sem upstream. `activation.js` sem alteração.
Não se presume que esses commits estejam no GitHub. Os seis comandos solicitados
foram inspecionados antes de qualquer mudança. Não há AGENTS.md aplicável encontrado.

## 3. Pre-analysis Reconciliation

[Reconciliação](bk-019-f08-reconciliation.md): matriz inicial e fontes verificáveis.
O backlog original, critérios oficiais completos F08 e pré-análise integral
independente não estão acessíveis no repositório. O briefing vinculante fornece
D-N1(a), AC-F08-01–20 e o veredito A. T01–T08 são reconstruídas, sem alegar que
reproduzem o backlog ausente. Foram consultados relatórios F01/v4/F04/F05/F06/F07,
remediações R-01/R-02/RV1, código, testes, README e runbooks. A aprovação técnica
F01–F07 é informação do briefing; este relatório não fabrica novas aprovações.

## 4. D-N1(a) Implementation

Registrada na [aceitação B](bk-019-f08-acceptance.md#b-d-n1a-contrato-final), README,
OpenAPI e decisão de divulgação. Endpoint canônico
`GET /api/institution/analytics/cohorts/`. Nenhum fallback v4. Histórico v4 mantém
leitura autorizada, perfis/restrições existentes, snapshots e orçamento original.
A decisão de contrato não libera H/F/T, DP operacional, T, gates ou produção.

## 5. F08 Tasks

| Task reconstruída | Entrega | Estado |
|---|---|---|
| T01 | contrato canônico e limites | IMPLEMENTED |
| T02 | E2E-1/2/3 em PostgreSQL real | VERIFIED: 18 testes focados aprovados |
| T03 | writers v4 retirados e painel v5 | IMPLEMENTED; ver testes |
| T04 | README/F06/D10/OpenAPI/documentação ativa | IMPLEMENTED |
| T05 | governança A–O e riscos R-01–R-09 | IMPLEMENTED |
| T06 | regressões backend/Node/Chrome/checks | VERIFIED: 2.936 backend; 224 Node; 59 Chrome |
| T07 | auditoria Git, gates, migrations, preservação | VERIFIED: sem migrations/staging/alterações dos módulos protegidos; gates fechados |
| T08 | relatório e evidências para Claude Code | IMPLEMENTED; HUMAN APPROVAL PENDING |

A associação T06–T08 é uma divisão de execução, explicitamente reconstruída.

## 6. Authoritative v4 Block

`backend/apps/institutions/monthly.py::publish_month` não contém mais o writer
histórico: retorna None antes de qualquer leitura/escrita/RNG/lock/retention/intent.
`privacy_accounting.py::reserve_release` também está retirado para impedir nova
release/charge pelo caminho inferior do guard F07. Esse guard recebe None e não
consome intent v4. Nenhuma flag ou perfil altera esses retornos.

`analytics_monthly` preserva cleanup e imprime a retirada; CLI mensal e lote
chegam ao mesmo writer indisponível. A busca runtime não encontrou outro criador
de snapshots v4 fora de migrations históricas. E2E-2 cobre chamadas diretas,
reserva, guard, CLI/lote, perfil legado, flags e gates v5 em fixture. Verifica
snapshot/release/charge e arquivos externos; proibição não depende da UI/CLI.
Escrita arbitrária de DBA/schema owner não é um caminho autorizado da aplicação.

## 7. v4 Historical Compatibility

`monthly_report`, validadores e leitura histórica não mudaram. Fixture de snapshot
protegido + release medida é consultável por GET/HEAD com gates/perfil de leitura
compatíveis e RBAC existente. SQL de escrita, novos registros e alterações de
bytes são proibidos nas asserções. Histórico de A não aparece em B. A tentativa
v5 permanece bloqueada em todo o trimestre quando há histórico v4 incompatível.
Nada é apagado, migrado, reclassificado, recontabilizado ou reembolsado.

O algoritmo antigo foi congelado em `tests/historical_v4.py`, com AST idêntica ao
baseline para os dois writers. Uma allowlist explícita em conftest o instala
somente em suítes históricas, com banco test_. Nenhuma aplicação importa esse
harness. O próprio módulo recusa importação sem pytest, settings de teste e banco test_. Não há setting/import runtime de bypass. Os testes matemáticos,
concorrência, idempotência, retenção e estados históricos permanecem exercitados.
Os novos testes F08 nunca instalam esse harness.

## 8. Institutional v5 Panel

Cliente usa v5 e recusa payload definitions_version diferente de 5. `render.js`
delega ao renderer existente `cohort-render.js`; o renderer v4 paralelo foi
retirado do painel. O filtro month usa input de calendário e não exige campos
`available_months` exclusivos da v4. H mensal e F/T trimestrais têm rótulos próprios.
Feedback exato possui card separado, contagens e proporções preservadas.

Estados incluem pendente, não consolidado, policy withheld, evidência protegida
insuficiente, classification_unavailable e desconhecido seguro. Ausência/supressão
não vira zero. Falha/503 limpa os dados anteriores sem fallback; não há ação de
publicar. Permissões backend, tenant/RBAC e filtros BK-017 não mudam. Node verifica
API/controller/renderer/erros/foco; Chrome executa painel real com sessões Django,
PostgreSQL e observação CDP das requisições v5, além de telas de 1366/390/375/320px.

## 9. E2E-1

Duas instituições com admins, membros, Assistants, documentos/chunks pgvector,
sessões anônimas Widget e credenciais/sessões BK-016 v2 reais de teste. APIs criam
Conversations e turnos, com UUIDv4 público. RAG, fallback, persistência, ownership,
contribuição, ledger e publicação são reais. Só embeddings e geração externa
são substituídos; não há chamada real OpenAI.

Normal, contexto insuficiente, erro técnico com USER persistida sem ASSISTANT,
intensidades 1/2–4/5+ e fronteira W=7 UTC atravessando mês são verificados. A e B
produzem contribuições distintas por Conversation. H/F são publicados para o
trimestre em banco descartável com P2; API v5 lê H mensal/F trimestral. Uma
variante usa RNG real, outra controla H apenas em teste para exercitar seleção
independente e serialização do intervalo F, mantendo RNG real de F.

A base externa é fixa, provisionada uma vez; journal/posição são separados e
validadores/locks reais. Doze releases/snapshots, trinta amostras de células,
25 linhas em cada stream. Repetição e Feedback não alteram snapshots/charges/
bytes nem chamam sampler. O ensaio não atesta utilidade ou autoridade de produção.

## 10. E2E-2

v4 histórica legível; writers runtime recusam publicação/reserva. CLI mensal,
lote e guard inferior não criam releases/snapshots/budget/intent. Gates de teste
v5 e perfil legado não reabrem v4. Histórico é preservado integralmente e continua
bloqueando composição v5 incompatível. Base da fixture histórica é provisionada
somente uma vez, antes das tentativas. Painel pede v5 e nunca usa v4 como fallback.

## 11. E2E-3

Dados com Conversations, Messages, classificações por gramática real e marcas
positivas existem. Uma política local não registrada/não aprovada é usada apenas
no cálculo puro para mostrar contribuição L1=60; não há domínio de produção ou
certificação artificial. Com H/F de laboratório já publicados, tentativa T não
cria release/charge/intent/categoria. DOMAIN_POLICIES=(), gates reais fechados e
estado real `withheld_by_policy`, themes=[]; demais estados ficam nos testes do
renderer. Teste verde não significa certificação temática.

## 12. Integrated Isolation

A×B validado na criação/ownership, Chat privado (inclusive admin não proprietário),
Widget com sessão válida contra Assistant estrangeiro, Integration v2 com sessão
válida contra Conversation estrangeira, busca pgvector escopada, contribuição,
API Analytics e Feedback exato. Dados de B não entram nos valores privados de A;
nenhum identificador/conteúdo bruto chega ao Analytics. RBAC inclui membro 403,
anônimo 401, filtros inválidos 400 e indisponibilidade 503 sem mutação de negócio.

## 13. Differential Privacy

Matemática H/F/T, P2, W=7, L1=60, q/ceiling e composição racional não mudam.
Intervalos protegidos/supressão/N1 permanecem. O único comportamento retirado é a
nova escrita v4 (incluindo reserva inferior), com validador histórico intacto.
Proteção por Conversation; múltiplas Conversations por pessoa não são limitadas.
Não se promete anonimato universal nem DP para plataforma inteira.

## 14. Feedback

Ratings/comentários/horários e métricas continuam exatos e fora da DP H/F/T.
E2E cria Feedback por todos os canais autorizados, lê contagens/proporções,
altera avaliação depois da publicação e confirma A×B e ausência de redraw/custo.
Filtros/relacionamentos e comentários BK-017 são preservados; painel os renderiza
como texto e não expõe transcript/localizador correlacionável de Message.

## 15. F05 Certification

Nenhuma certificação humana foi criada. G/censo completo/zero divergências,
taxonomia de cinco categorias, DomainPolicy/subconjuntos, retenção, preparação,
utilidade e atestação humana permanecem inalterados. Pendentes revisão humana
independente, utilidade, aprovação de domínio/instituição e futura produção.

## 16. Documentation

README agora descreve v5/H/F/T/F05–F07/D-N1(a), limites por Conversation e ausência
de produção. Três documentos F06 recebem apenas notas de supersessão referentes
à retirada v1 em `bb50979`; seus resultados/status históricos são preservados.
Isso não atesta cutover no ingresso real. OpenAPI v4 descreve proteção geométrica
histórica sem negar toda DP nem prometer proteção por pessoa; v5 é canônica.
Documentação ativa de API, painel, decisão e runbook F07 aponta para F08.

## 17. Risk Register

Registro completo na [aceitação K](bk-019-f08-acceptance.md#k-registro-consolidado-de-riscos):
R-01 pessoa/múltiplas Conversations; R-02 Feedback exato; R-03 last_login;
R-04 IDs secundários; R-05 certificação temática; R-06 quarentena conservadora
R-02 do protocolo F07; R-07 infraestrutura ausente; R-08 histórico v4/v5;
R-09 fontes originais ausentes. Cada risco tem cenário, impacto, mitigação,
status, evidência, dependência, etapa, responsável e autoridade. Responsáveis e
aceitantes desconhecidos: A DEFINIR. Nenhum aceite é presumido.

## 18. Acceptance Criteria

A [matriz AC-F08-01–20](bk-019-f08-acceptance.md#matriz-ac-f08-do-briefing-vinculante)
reporta cada ID individualmente: implementação/arquivo, teste/evidência, resultado,
status e pendência. Critérios do briefing são verificáveis; equivalência com
backlog original ausente não é inventada. AC01 fica IMPLEMENTED, registrado em
arquivos para futuro versionamento, pois o usuário proibiu commits. AC15/16/20
não são marcados VERIFIED por simples existência de texto; revisão humana é
HUMAN APPROVAL PENDING.

## 19. Files Changed

| Task | Arquivos | Justificativa |
|---|---|---|
| T01/T03 | backend/apps/institutions/monthly.py; privacy_accounting.py | retirada incondicional de ambos writers, preservando leitor/validador |
| T01/T03/T04 | institutions/analytics.py; cohort_api.py; cohort_reporting.py | descrições canônicas e históricas; somente comentário em reporting |
| T03 | institutions/management/commands/analytics_monthly.py | comunicar retirada; cleanup e call path preservados |
| T03 | web/static/web/js/panel/api.js; render.js; cohort-render.js; web/templates/web/panel.html | cliente/renderer/filtro/Feedback/comunicação v5 |
| T02/T06 | backend/tests/test_f08_acceptance.py | E2E e invariantes de contrato/security/schema/gates |
| T06 | backend/tests/historical_v4.py; conftest.py | preservar regressões matemáticas/históricas sem runtime bypass |
| T03/T06 | backend/tests/js/panel-analytics.test.mjs; panel-cohort-analytics.test.mjs; panel-browser-smoke.mjs | testes migrados ao contrato v5 e rede CDP real |
| T04 | README.md; docs/architecture/api.md; institutional-administration.md; analytics-disclosure-decision.md | documentação ativa coerente |
| T04 | docs/bk-019-f06-implementation-report.md; bk-019-f06-d10-closure-assessment.md; bk-019-f06-runbook.md; bk-019-f07-operations-runbook.md | supersessão histórica e procedimentos atuais |
| T01/T05/T07/T08 | docs/bk-019-f08-reconciliation.md; bk-019-f08-acceptance.md; bk-019-f08-implementation-report.md; bk-019-f08-verification.json | fontes, governança, relatório, resultados e hashes |

Inventário exato/digests e Git final estão no JSON. Sem migrations novas.

## 20. Verification

| Verificação final | Resultado |
|---|---|
| Backend completo, PostgreSQL real, defaults do repositório | **2.936 passed**, 1 deselected, 0 failed/errors/skips, 5 warnings; 938,10 s |
| F08 focada depois do reforço do isolamento Widget válido | **18 passed**, 0 failed/errors/skips; 23,74 s |
| Node, todos os arquivos *.test.mjs | **224 passed**, 0 failed/skipped/cancelled |
| Chrome/CDP com sessões Django e PostgreSQL | **59 passed**, 0 failed |
| Propriedades históricas focadas após corrigir harness e adicionar guarda de importação | **44 passed**; também incluídas na regressão completa |
| Ruff check / format --check | exit 0; 371 arquivos formatados |
| Django manage.py check | exit 0; sem problemas |
| makemigrations --check --dry-run | exit 0; No changes detected |
| OpenAPI spectacular --validate | exit 0 |
| Guarda do módulo histórico em processo sem pytest | importação recusada antes de qualquer escrita |
| git diff --check e auditoria AST/arquivos protegidos | exit 0; invariantes preservados |

A rodada backend completa começou com o comportamento runtime final. O reforço
posterior da asserção de sessão Widget válida e a redação de schema receberam
rodada focada final de 18 testes; não houve mudança de lógica runtime depois de
iniciada a regressão completa. O único deselected é a integração Redis opt-in,
excluída por `-m 'not integration'` do repositório, **não executada**. Os cinco
avisos pytest são de `record_property` incompatível com o formato JUnit xunit2
em testes preexistentes de limites de integração, retenção F05, remediação F05
e indexação concorrente; não representam skips ou falhas. XML e logs estão
disponíveis. Nenhum teste backend foi removido ou marcado skip para obter essa
rodada verde. Os testes frontend v4 foram atualizados ao contrato v5; as
propriedades matemáticas históricas backend foram preservadas.

Comandos, exits, contagens, skips/deselections e hashes estão em
[bk-019-f08-verification.json](bk-019-f08-verification.json). Logs e JUnit locais
em `.pytest_cache/f08`. Testes Redis opt-in excluídos não são tratados como
executados. Chrome não ensaia leitor de tela ou SMTP real.

Rodadas exploratórias foram preservadas na evidência: cinco reprovações antes
da barreira; dois E2E com expectativa equivocada sobre sessão expirada; falhas
do harness histórico por globals removidos da reserva; duas rodadas Chrome com
interceptação tardia de fetch; dois testes com expectativa 401 onde sessão válida
estrangeira retorna corretamente 404. As correções foram nos testes/harness, sem
alterar autorização, DP ou protocolo runtime para adequar o resultado.

## 21. F01–F07 Preservation

AST do leitor mensal, validador de release e código v5 preservada; AST de ambos
writers históricos arquivados é idêntica ao baseline. Sem alterações em schemas,
migrations, settings de gates, disclosure, contribuições, mecanismos DP, ledger,
external_evidence, publication_journal, gramática, certificação ou retenção.
Regressão pertinente cobre concorrência/locks/MVCC/constraints/append-only,
H/F/T/P2/W/L1, N1/N2/R1/R2, F05, UUID F06, v1 retirada, preparo/cleanup F07,
R-01/R-02/quarentena/RV1 e recuperação sem redraw. A regressão matemática v4 usa
isolamento histórico explícito; sua publicação runtime é proibida por E2E-2.

## 22. Git Final State

HEAD/branch preservados. Nenhum commit, staging, push, merge, rebase, amend, PR,
reset ou clean. Não havia alterações preexistentes; `activation.js` intacto.
As mudanças ficam na árvore para revisão independente, sem presumir presença no
GitHub. O JSON lista arquivos modificados/novos, index vazio e auditoria do diff.

## 23. Production Gates

Auditoria efetiva: activity/themes/cohort/isolated_test/capture=False;
ACTIVITY_RELEASE_APPROVED/THEMES_RELEASE_APPROVED/
THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED/THEMES_PRODUCT_PRIVACY_APPROVED=False;
COHORT_RELEASE_APPROVED/THEMATIC_COHORT_COVERAGE_APPROVED=False;
perfis de produção None, DOMAIN_POLICIES=(), W=7; autoridade externa não configurada.
Nenhum gate real foi habilitado. Somente fixtures reversíveis em bancos test_
exercitam publicação. Testes não autorizam divulgação real.

## 24. Marco 1

Critérios técnicos implementados e submetidos à evidência final. A aprovação
independente F08 continua HUMAN APPROVAL PENDING. Portanto, o Codex não formaliza
`BK-019 — TECHNICALLY COMPLETE` como revisão já aprovada. Checklist M registra
esta distinção e permite ao Claude revisar o diff e os ensaios.

## 25. Marco 2

Bloqueado. Não há produção/staging representativo, autoridade externa confiável,
armazenamento resistente a rollback, scheduler, retenção monitorada, alertas,
backup/restore comprovados, reconciliação operacional, cutover D10 real,
certificação humana/utilidade/domínios, aceite de riscos, responsáveis, perfil e
autorização expressa para gates. Nenhuma dessas evidências foi fabricada.

## 26. Remaining Findings

- **INFORMATIONAL / F-06:** backlog original, critérios oficiais integrais e
  pré-análise integral ausentes; rastreabilidade limitada, identificada como tal.
- **HUMAN APPROVAL PENDING:** revisão independente F08 e aceitações R-01–R-09.
- **EXTERNAL DEPENDENCY:** itens do Marco 2, incluindo R-06/quarentena conservadora
  e R-08/composição histórica. Limitações intencionais preservadas, sem bypass.
- Findings técnicos F-01–F-05: tratados por documentação, E2E, contrato, OpenAPI
  e registro consolidado, sujeitos à revisão independente. Não se declara que
  o Claude já aceitou essas correções.

## 27. Final Status

**F08 TECHNICAL IMPLEMENTATION COMPLETE — READY FOR INDEPENDENT REVIEW**

Significa preparação técnica para revisão; não significa aprovação independente
da F08, encerramento formal já aprovado do BK-019 ou autorização operacional.
