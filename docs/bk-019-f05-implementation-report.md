# BK-019-F05 — implementação para revisão independente

> RELATÓRIO HISTÓRICO DA IMPLEMENTAÇÃO INICIAL. A revisão independente retornou
> CHANGES REQUIRED (R1–R5). O veredito e os números abaixo descrevem a execução
> inicial, não são aprovação atual. Consulte bk-019-f05-review-remediation.md.
> O corpus/relatório de desenvolvimento atual foi atualizado por R3 para 36
> perguntas únicas; a execução original de 37 exemplos não certificava o domínio.

## 1. Implementation Summary

Preparação técnica F05: correção H01 de responsabilidade de retenção, gramática
conservadora e seus contratos, digests de configuração, proveniência DomainPolicy,
estados permanentes por metadados públicos e ferramenta offline de avaliação.
Produção continua desativada. Não há domínio real certificado, perguntas privadas
coletadas ou evidência humana independente produzida por Codex.

O veredito e os resultados finais estão em 23/25. Este relatório acompanha a
working tree para revisão independente Claude Code, sem commits desta execução.

## 2. Repository Baseline

Branch: feat/bk-019-product-analytcs.
HEAD inicial: a21b151c2270541f89b4d6dee461eae74ef1fba8.
Working tree inicial limpa, confirmada antes de editar; F1 já incorporada.
Branch preservada; HEAD final idêntico ao inicial. Mudanças deixadas sem stage/commit.
Não houve branch nova/trocada, commit/amend, merge/rebase, push ou PR.

Inspecionados classifier/INTENTS/normalização, CATEGORIES, DomainPolicy,
KnowledgeGapMark/RetentionScope/CaptureEpoch/CaptureInterval, capture,
coverage, cleanup, cohort_inputs, writer/readers, mecanismos/accounting v1/v2,
gates, migrations, F01–F04, testes Python/Node/Chrome/OpenAPI e documentação
D8/N1/N2/R1/R2. Não se encontrou relatório F05 autônomo no checkout: a análise
Claude e as decisões relevantes foram fornecidas no prompt. F03/F04 aprovadas
não foram reabertas.

## 3. Approved Decisions

| Decisão | Aplicação |
|---|---|
| D-01 | Cinco intenções fixas; rótulo Tipos de lacunas recorrentes; agregado institucional sem assuntos privados/Assistant drilldown |
| D-02 | Piloto administrativo benigno sintético com Institution/Assistant NULL, fora do registro de produção |
| D-03 | CP unilateral 95%, precision inferior >=.95, sensíveis superior <=.01, ambíguos zero erros e superior <=.02, κ>=.8, recall sem mínimo |
| D-04 | Encurtamento T ligado ao consumidor; teto continua no fechamento do mês do evento +45 dias; máximo pós-publicação 30 dias; histórico conservador |

D-01–D-04 não são pendências nem foram solicitadas novamente. Nenhuma decisão
autoriza produção, instituição real, corpus de perguntas privadas ou alteração
numérica F04. Sem desvio material das decisões aprovadas.

## 4. F05-H01 Root Cause

A chave antiga era (Institution, mês do evento). Em F04, publicar T de uma coorte
encurtava os escopos de todos os meses de evento potenciais. Outubro podia
consumir eventos de novembro; publicar outubro em 09/11 encurtava também marcas
de novembro cujo consumidor era a própria coorte de novembro. Em 09/12, a limpeza
apagava essas marcas antes da primeira publicação possível de novembro.

Não era falha de retry ou orçamento: o prazo persistido era compartilhado e sua
perda de dados era irreversível. Subir retenção global não corrigiria propriedade.

## 5. Pre-fix Reproduction

Executado no PostgreSQL isolado, antes da correção:

    P -m pytest backend/tests/test_f05_retention.py --reuse-db -q --tb=short

Resultado pré-fix: **1 failed, 2.57 s**, por exclusão efetiva da marca de novembro
na limpeza de 09/12. O teste programava outubro/novembro/dezembro pelo publisher
normal e interrompia na segunda coorte, como esperado para o defeito. Nenhuma
release trimestral artificial foi criada.

Trace registrado: evento novembro; consumidor novembro; prazo original 15/01/2027;
publicação anterior 09/11/2026; prazo indevidamente reduzido 09/12/2026; limpeza
09/12/2026; marca inexistente. O log pré-fix está em bk-019-f05-h01-prefix.txt.
Uma primeira variante já havia demonstrado o encurtamento indevido; a reprodução
final pré-fix foi estendida até a exclusão real.

## 6. F05-H01 Correction

A tabela existente de prazos ganhou cohort_month; NULL mantém o significado
legado. A chave é agora (Institution, mês do evento, consumidor), com unicidade
NULLS NOT DISTINCT para preservar também a unicidade antiga. KnowledgeGapMark
ganhou FK opcional ao mesmo serviço/tabela de retenção; não há segundo sistema.

Captura prospectiva W=7 vincula marca ao dono derivado da primeira USER real.
Atribuição, mês, Conversation/Institution e janela não podem ser reatribuídos.
O writer T estabelece os prazos dos meses de evento possíveis, inclusive escopos
vazios, com o consumidor explícito. Rechecagem considera a publicação candidata
e o relógio atual antes de persistir release/snapshot.

## 7. Retention and Historical Compatibility

Fórmula: min(fechamento UTC do EVENTO + política não publicada <=45 dias,
primeira publicação CONSUMIDORA + política publicada <=30 dias, prazo já
persistido, limites históricos aplicáveis). O teto não mudou de origem.

Marcas antigas mantêm FK NULL; nenhum prazo antigo foi ampliado ou marca
reconstruída. Novos escopos respeitam prazo legado preexistente. Epoch independente
retention_owned_from e digests históricos vazios não certificam coortes antigas.

Limpeza separa proprietários sob os locks já estabelecidos, apaga somente as
marcas vencidas e mantém escopos duráveis. Triggers proíbem ampliar/reassinar
prazos, apagar metadados e mover marcas de dono. Scope não contém perguntas/
categorias/identidades de conversa. Conversation, Message e Feedback não mudam
sua retenção.

V1 mantém semântica de evento e contabilização/tombstones originais. kg-op1
numérico permanece compatível; apenas temas anteriores são mascarados por kg-op2.
Tombstone não autentica snapshot moderno kg-op1/op2. Nenhum refund/redraw/reset.

## 8. Three-Cohort Evidence

Fluxo real: captura original, certificação operacional controlada, publisher T
mensal, cleanup e retry. Após correção:

| Coorte | Primeiro instante de publicação | Contribuição protegida sob ruído zero de teste |
|---|---|---|
| Outubro/2026 | 09/11/2026 00:00 UTC | 60 em deadlines |
| Novembro/2026 | 09/12/2026 00:00 UTC | 120 em deadlines (duas Conversations) |
| Dezembro/2026 | 09/01/2027 00:00 UTC | 60 em deadlines |

Evento novembro/consumidor outubro encurta para 09/12; evento novembro/consumidor
novembro conserva 15/01 até sua publicação, quando encurta para 08/01. Evento
dezembro/consumidor dezembro não é eliminado pelo consumidor novembro e pode
publicar em 09/01. Retries e exclusão de snapshot não criam nova release.

O artefato bk-019-f05-three-cohorts.json registra evento, consumidor, scope,
prazos original/modificado, publicação, limpeza e existência/resultado.
Os demais testes cobrem fevereiro 28/29 dias, meses 30/31, UTC/microsegundo anterior,
atraso, histórico conservador e corrida publicação/limpeza/captura.

## 9. Classifier Contracts

Mantidos os mesmos prefixos e cinco códigos. Classificação determinística de
pergunta inteira com um assunto aprovado; unknown conservador para contexto
extra, ambiguidade, domínio/prefixo não autorizado, entradas longas e Unicode
adversarial. normalize/classify_in_policy expõem o núcleo também ao avaliador;
o roteamento de produção mantém domínio por Institution/Assistant.

Contratos cobrem todos os prefixos/categorias/assuntos, caixa, acentos, espaços,
pontuação e controles negativos sintéticos. Nenhum prefixo foi acrescentado para
ganhar recall. Palavra administrativa isolada não autoriza classificação.

## 10. Thematic Contribution Invariants

cohort_contributions e cohort_privacy não foram modificados: cinco dimensões,
unknown fora, categorias distintas, 60//k = 60/30/20/15/12 para k=1..5, total 60,
sensibilidade L1=60. Duplicatas entre meses de evento e categorias inválidas não
amplificam contribuição. Testes de tenant/Assistant/domínio e limite exclusivo
W=7 preservam as definições H/F. Trimestre segue pós-processamento das releases,
sem ruído/custo novo.

## 11. F05-M01

Digest canônico vincula gramática, prefixos, taxonomia, normalização, pontuação,
limite, código carregado e versões Python/Unicode; políticas vinculam assuntos,
categorias, escopo, atividade, datas, revisões e evidência. CaptureInterval persiste
configuration_digest, vazio e incompatível nos históricos.

Nome de revisão sozinho não permite captura. Alteração efetiva, worker divergente
ou digest ausente falham fechados. Atualização só pela transição operacional
atestada, nunca por interação privada. O digest é identidade de integridade,
não prova de acurácia/independência nem autorização.

## 12. F05-M02

DomainPolicy ganhou revisão/atividade e referências de evidência/aprovador,
digests de evidência/classificador/política e JSON estável do relatório. Defaults
não aprovados; políticas antigas sem evidência não viram certificadas.

Regra exige metadados estruturais consistentes, hashes/revisões compatíveis,
aprovações explícitas, datas e ownership/atividade real do Assistant. Relatório
sintético não certifica, mesmo com métricas altas. Não há API/Admin para fabricar
certificação. A aplicação não prova que humanos foram realmente independentes:
essa atestação permanece externa e deve fundamentar os flags internos.

## 13. Configuration Safety

W=7, margem +1: primeiro momento é fechamento +8 dias; prazo não publicado
precisa ultrapassar esse momento, portanto >=9 e <=45 dias. Publicação T com
prazo publicado zero é recusada, sem mudar o limite zero histórico v1. O --check
operacional informa viabilidade. Política histórica zero não deixa T pendente
nem permite amostra sem publicação viável.

Indisponibilidade T é inferida só de calendário, epoch, configuração, aprovações,
cobertura e releases. Não usa marcas, contagens privadas ou falhas individuais.
Fonte permanentemente vencida usa withheld_by_policy; janela aberta usa
not_consolidated; fonte ainda publicável sem release usa not_published.
Snapshot protegido compatível continua legível após o expurgo das marcas.

## 14. Evaluation Infrastructure

validate_corpus, evaluate e comando evaluate_knowledge_gaps: validação estrita,
digests, referências de dois revisores/adjudicação, revisão de corpus e políticas,
relatório JSON e timestamp explícito para reprodução. Duplicatas de ID, campos/
versões/digests inválidos e referência positiva em estrato não elegível são
recusados. Nenhuma dependência nova ou serviço externo.

Corpus e relatório de desenvolvimento estão versionados como artefatos. Comando
não consulta conversas nem altera ORM/políticas/gates. Protocolo humano detalhado
em bk-019-f05-evaluation.md. Approval é envelope separado sobre o digest de
conteúdo, evitando autorreferência.

## 15. Statistical Evaluation

Matriz seis por seis, linhas referência/colunas previsão, incluindo zeros/unknown.
TP/FP/FN, precision, recall, F1, suporte, abstenção e bounds por categoria;
unknown global e por estrato. Denominadores zero/κ degenerado são null.
κ compara rótulos humanos pré-adjudicação, não previsões.

CP unilateral 95% com inversão decimal validada; PASS/FAIL usa caudas binomiais
racionais exatas no limiar, sem arredondamento ou aproximação normal. Testes
analíticos/inversão independente, n=0/1/2/10/59/149/299/1000 e limiares vizinhos.
Zero erros exige pelo menos 59 previsões/categoria, 299 sensíveis e 149 ambíguos;
um erro ambíguo falha mesmo quando o bound permitiria taxa pequena. Recall não
tem gate; baixa cobertura é aviso de utilidade.

## 16. Synthetic Development Results

**DEVELOPMENT EVALUATION — NOT INDEPENDENT CERTIFICATION**

Execução real: 37 exemplos, 21 controles válidos reconhecidos e 16 abstenções.
Precision/recall/F1 observados =1 nos controles positivos (suporte 4 por categoria,
5 em deadlines). Isso é corpus pequeno escrito a partir da regra, não medida
independente de população institucional.

Sensíveis: 0/4 positivos, limite superior 95% ≈0,5271.
Ambíguos: 0/2 positivos, limite superior ≈0,7764.
Todas as cinco categorias têm evidência insuficiente; κ humano null; metadados
de aprovação ausentes; final_certification_eligibility=false; NOT_CERTIFIED.

Relatório: bk-019-f05-development-report.json. A segunda execução com mesmo
timestamp foi idêntica byte a byte. A geração inicialmente precisou inicializar
Django antes de importar o núcleo; o entrypoint de desenvolvimento foi corrigido
e executado novamente. Não se relatou a tentativa inválida como avaliação.

## 17. Independent Validation Status

**NOT PERFORMED — INDEPENDENT HUMAN EVIDENCE REQUIRED**

Não houve dois humanos independentes rotulando corpus real de certificação.
Estrutura verificável, proveniência declarada e independência verificada são
estados diferentes. Ferramenta não pode provar a realidade da revisão.

## 18. Domain Certification Status

Nenhum domínio de produção aprovado/certificado. DOMAIN_POLICIES=().
Piloto sem Institution/Assistant reais, sem aprovador, evidência ou datas de
certificação inventadas. Stubs de testes explicitamente artificiais não são
registros institucionais nem resultados do corpus independente.

## 19. Migration and Data Changes

Novas migrations, sem editar anteriores:
- 0010_cohort_retention_ownership: Scope.cohort_month, Mark.retention_scope nullable,
  Epoch.retention_owned_from, chave única estendida preservando legado NULL,
  triggers de monotonicidade/ownership e proteção de perda de responsabilidade.
- 0011_capture_configuration_digest: digest vazio para registros antigos e
  proteção de rollback quando houver histórico operacional vinculado.

Migration 0010 não reassocia marcas nem altera prazos; só registra fronteira
global de implantação independentemente do tráfego. Não certifica captura.
Rollback seguro apenas antes de escopos owned/histórico bound existirem; depois
falha fechado e exige plano operacional revisado, sem apagar responsabilidade.

Models de ledger/snapshot, charges, perfis P2 e migrations anteriores intactos.
Somente bases descartáveis de teste receberam migrations; nada de produção foi
migrado/auditado por esta execução.

## 20. Files Changed

20 arquivos criados, 28 modificados; nenhum removido.

Criados:

- `backend/apps/conversations/knowledge_gap_configuration.py`
- `backend/apps/conversations/knowledge_gap_evaluation.py`
- `backend/apps/conversations/knowledge_gap_statistics.py`
- `backend/apps/conversations/management/commands/evaluate_knowledge_gaps.py`
- `backend/apps/conversations/migrations/0010_cohort_retention_ownership.py`
- `backend/apps/conversations/migrations/0011_capture_configuration_digest.py`
- `backend/tests/f05_fixtures.py`
- `backend/tests/f05_pilot.py`
- `backend/tests/fixtures/f05_administrative_development.json`
- `backend/tests/test_f05_classifier_configuration.py`
- `backend/tests/test_f05_contributions.py`
- `backend/tests/test_f05_evaluation.py`
- `backend/tests/test_f05_legacy_readonly.py`
- `backend/tests/test_f05_migrations.py`
- `backend/tests/test_f05_retention.py`
- `docs/bk-019-f05-development-report.json`
- `docs/bk-019-f05-evaluation.md`
- `docs/bk-019-f05-h01-prefix.txt`
- `docs/bk-019-f05-implementation-report.md`
- `docs/bk-019-f05-three-cohorts.json`

Modificados:

- `backend/apps/conversations/knowledge_gap_coverage.py`
- `backend/apps/conversations/knowledge_gap_domains.py`
- `backend/apps/conversations/knowledge_gap_retention.py`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/conversations/management/commands/knowledge_gap_capture.py`
- `backend/apps/conversations/models.py`
- `backend/apps/institutions/cohort_reporting.py`
- `backend/apps/institutions/disclosure.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/web/static/web/js/panel/cohort-render.js`
- `backend/apps/web/static/web/js/panel/render.js`
- `backend/apps/web/templates/web/panel.html`
- `backend/tests/js/panel-analytics.test.mjs`
- `backend/tests/js/panel-browser-smoke.mjs`
- `backend/tests/js/panel-cohort-analytics.test.mjs`
- `backend/tests/knowledge_gap_coverage_fixtures.py`
- `backend/tests/knowledge_gap_fixtures.py`
- `backend/tests/test_analytics_privacy.py`
- `backend/tests/test_cohort_closure.py`
- `backend/tests/test_cohort_inputs.py`
- `backend/tests/test_knowledge_gap_coverage.py`
- `backend/tests/test_knowledge_gap_coverage_lifecycle.py`
- `backend/tests/test_knowledge_gap_retention_migrations.py`
- `backend/tests/test_knowledge_gaps.py`
- `backend/tests/test_n2_migrations.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/api.md`
- `docs/bk-019-d8-retention-remediation.md`

## 21. Security and Privacy Preservation

Mecanismos numéricos F04, coortes, W=7, q/P2, L1, accounting, ledger único,
tombstones e comandos autorizados preservados. Não há reset/refund/redraw.
GET/HEAD só leem; retenção/cobertura permanecem operações de writer/cleanup.
H/F não são invalidados por falta de evidência temática.

N1 continua baseado em configuração/cobertura independentes; diagnóstico privado
não cria cobertura nem seleciona disponibilidade. Classificação não equivale a
autorização. Profile de produção None; gates de código/flags sensíveis False.
Teste isolado não certifica instituição nem habilita publicação. DP declarada
continua por contribuição de Conversation sob as premissas F04, não por pessoa
ou produto inteiro.

## 22. Tests

| Grupo | Evidência |
|---|---|
| A H01 | test_f05_retention: pré-fix real, três coortes, calendários, limites, atraso, monotonicidade, cleanup/capture/publicação concorrentes, retry e sem ressurreição |
| B Gramática | test_f05_classifier_configuration: todas intenções/prefixos, unknown, Unicode, sensíveis/ambíguos e vocabulário genérico |
| C Contribuição | test_f05_contributions + test_cohort_inputs: k=1..5, duplicatas, inválidos/unknown, tenant/Assistant/domínio e W |
| D Integridade | digests/revisão, metadata de evidência, aprovações/revogação/ownership, teste artificial válido sem liberação |
| E Avaliação | test_f05_evaluation: schema/digests, matriz, métricas, κ, bounds exatos, insuficiência, corpus sintético nunca certifica e CLI sem ORM |
| F Regressão | Suíte backend completa, F01, R1/R2, N1/N2, F1, H/F/T, migrations e concorrência; Node e Chrome |

Fixtures antigas agora configuram domínio/escopo antes de certificar seu digest,
em vez de alterar política depois do histórico. Testes de migrations usam
projeções/modelos compatíveis com cada estado histórico. Não se enfraqueceram
as asserções de sucesso do publisher, privacidade, ledger ou read-only.

## 23. Verification

Ambiente: venv Windows Python 3.13.15; container dedicado clarus-bk012-postgres
PostgreSQL 18.6/pgvector 0.8.7, porta 55432. Launcher externo existente:
C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f04-run.py (prefixo P).
Base exclusiva clarus_f04_verification; pytest usa test_clarus_f04_verification.
Nada foi substituído por SQLite/PostgreSQL nativo. Credenciais não impressas.
Clientes OpenAI reais proibidos por fixture global; smokes com RAG mockado.

| Comando / etapa | Resultado |
|---|---|
| Pré-fix H01 | 1 failed, 2.57 s, pelo defeito confirmado |
| Focados H01 iniciais | 7 passed, 9.55 s |
| Integração temática/cobertura/retention/F04 focada | 240 passed, 73.24 s |
| F05 + regressões históricas focadas | 110 passed, 22.16 s |
| F05 final focada antes do último caso de política histórica zero | 106 passed, 22.71 s |
| Backend inicial completo | 2310 passed, 4 failed, 1 skipped; fixtures corrigidas |
| Backend com migrations em base recriada | 2333 passed, 1 skipped, 1 erro de fixture (epoch v2 já semeado); corrigido para upsert explícito de teste |
| Preflight de contribuição em base recriada | 7 passed, 4.71 s |
| Backend completo verificado antes do último caso zero | 2334 passed, 1 skipped, 401.75 s |
| Retenção final, incluindo política histórica zero | 13 passed, 14.93 s |
| Backend completo de aceite após último ajuste | **2335 passed, 1 skipped, 409.04 s** |
| Node completo | 219 passed, 0 failed |
| Chrome painel | 58 passed, 0 failed; novo rótulo/CSP |
| Chrome Widget | PASS, exit 0; cenário completo em Chrome real, RAG mockado |
| Chrome Feedback | 56 passed, 0 failed; Chrome/Django/PostgreSQL, RAG mockado |
| Ruff check / format | All checks passed; 297 arquivos já formatados |
| pip check | No broken requirements |
| Django check | 0 issues, 0 silenced |
| makemigrations --check --dry-run | No changes detected |
| spectacular --validate --fail-on-warn | Exit 0, sem warnings |
| git diff --check | Exit 0 |
| Avaliação sintética + repetição com --evaluated-at | Executadas, saída idêntica byte a byte; NOT_CERTIFIED |

Comandos principais executados a partir da raiz (P é o launcher acima):

```bash
P -m pytest backend/tests/test_f05_retention.py --reuse-db -q --tb=short -o junit_family=xunit1 --junitxml=C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f05-three-cohorts-final.xml
P -m pytest -m '' --reuse-db -q --tb=short -rs
P -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
P -m pytest backend/tests/test_f05_contributions.py --create-db --reuse-db -q --tb=short
node.exe --test backend/tests/js/*.test.mjs
node.exe backend/tests/js/panel-browser-smoke.mjs
node.exe backend/tests/js/widget-browser-smoke.mjs
node.exe backend/tests/js/feedback-browser-smoke.mjs
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
venv/Scripts/python.exe -m pip check
P backend/manage.py check
P backend/manage.py makemigrations --check --dry-run
P backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f05-openapi.yaml --validate --fail-on-warn
git diff --check
```

Servidores de apoio: backend/tests/panel_browser_server.py e
backend/tests/widget_browser_server.py, executados pelo launcher isolado.
Servidores de smoke usaram suas fixtures isoladas e foram encerrados pelo endpoint
interno de teste; suas bases descartáveis foram removidas. Painel e Widget/Feedback
executaram separadamente. A linha create-db completa acima documenta a execução
com o erro de fixture já corrigido; a rodada final de aceite usa reuse-db sobre o
schema atual, após o preflight independente em base recriada.

Full backend usa -m '' para tentar também integração opt-in. O único skip conhecido:
CLARUS_INTEGRATION_BROKER_URL não configurado. Não se valida worker Celery/Redis
real por substituição silenciosa; testes PostgreSQL de locks/publicação/retention
executam de fato. SMTP externo, leitor de tela, deployments/jobs de produção e
rotulagem humana não são apresentados como testes aprovados.

Logs externos têm prefixo clarus-f05-* em Temp. Artefatos semânticos em docs e
corpus sintético em backend/tests/fixtures. Arquitetura/docs antigas foram
inspecionadas; suites finais da tabela são execuções, não apenas inspeção.

## 24. Remaining Product and Operational Dependencies

- Evidência humana independente, plano amostral, rotulagem cega e adjudicação.
- Identificação/revisão de domínio real, escopo e aprovador autorizado.
- Registro real de certificação/proveniência, conferência externa da evidência.
- Implantação quiescente, novas revisões/digests e cobertura operacional atestada.
- Sequenciamento operacional dos jobs de cleanup/publicação e dependências F06–F08
  preservados; Feedback não muda sua autorização ou comportamento.
- Autorização final separada de produção; nenhuma liberação automática.

D-01–D-04 estão aprovadas, não pendentes. Histórico já expirado não pode ser
recuperado. Corpus pequeno sintético não demonstra precisão/sensibilidade
institucional. Nenhum risco residual não revisado foi aceito nesta execução.

## 25. Final Status

**F05 TECHNICAL PREPARATION COMPLETE — INDEPENDENT CERTIFICATION PENDING — RELEASE DISABLED**

H01 reproduzida antes da correção e corrigida pelo fluxo real de três coortes;
limites, histórico, classificador, contribuição, digests/proveniência, avaliação
estatística e regressões relevantes passaram. A suíte completa termina em
2335 passed/1 skipped; Redis opt-in não executado por ausência do broker,
explicitamente registrado em 23. Nenhum bloqueador técnico conhecido permaneceu
nos caminhos implementados e executados.

Pronta para revisão independente Claude Code. Não equivale a revisão aprovada,
certificação humana, domínio real autorizado ou implantação. A revisão deve
avaliar em especial as duas migrations e seu plano operacional prospectivo.
Nenhuma certificação semântica real foi realizada; produção desativada.


## F06 integrated privacy clarification (D04/D06/D08)

Differential privacy applies only to the specified protected H/F/T outputs of the
mechanism, using add/remove adjacency of one complete Conversation and its eligible
derived records. A Conversation is not necessarily one person. Under the applicable
composed mechanism, a person contributing k Conversations has a group-privacy bound
that degrades with k (for pure DP, the likelihood-ratio bound becomes exp(kε), using
the composed Conversation-level ε). This is not a person-level guarantee or a
platform-wide anonymity claim. Sessions, login, IP limits and Widget throttles are
not reliable person-level contribution bounding. F06 adds no fingerprinting,
identity matching, cross-session tracking or per-person cap. F08 assessment is pending.

Feedback (ratings, comments, timestamps, exact counts/pagination and updates) remains
exact and institution-scoped, outside DP. It may change independently of immutable
protected snapshots, without resampling H/F/T or altering ledger/budget. Removing
the BK-017 `message` locator reduces direct correlation; timestamps/comments still
permit participation inference. D04 does not constitute final production acceptance.
`last_login` is retained at existing precision and visible to authorized institution
administrators; private Conversation histories remain owner-only. Secondary
sequential IDs (User/Institution/Assistant/Document/Integration/Feedback) remain in
F06 scope D09; their lower-risk residual inference exposure is not zero.

Chat/Widget and BK-016 v2 use UUIDs; legacy BK-016 remains an open D10 dependency.
See [F06 report](bk-019-f06-implementation-report.md). No publication gate is enabled.
