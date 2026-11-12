# BK-019-F04 — fechamento técnico para revisão Claude Code

## A — Resumo executivo

Implementados J1–J5 e os cinco grupos da F04 sobre a arquitetura C existente.
H/F têm gates protegidos versionados, T01 permanece como intervalo após H válido
e F usa seleção trimestral por H independente. T tem caminho técnico de domínio,
cobertura operacional e retenção v2 testável, com publicação/API de produção
bloqueadas. Nenhum model ou migration foi alterado, nenhum histórico foi apagado,
redefinido ou reamostrado. Esta entrega não autoriza produção nem aprova temas.

**F04 tecnicamente pronta para revisão independente; divulgação de produção desativada.**
A verificação final e o veredito constam em H/L abaixo. As mudanças são entregues
na working tree, sem commits, para revisão independente.

Baseline confirmado antes de editar: branch `feat/bk-019-product-analytcs`, HEAD
`84351c9d7d3f850b9ad598c45aab1c4ca7f6804d`, working tree limpa. Foram consultados
os relatórios F01/F04, remediações N1/N2/D8 e R1/R2, decisões de divulgação,
contrato, fixtures e código H/F/T/accounting v2. Não há relatório F03 autônomo nem
arquivo original do backlog/estudo completo neste checkout, como já registrava o
relatório anterior. F03 é tratada como aprovada conforme a instrução do produto;
não houve redesenho de coortes/composição/ledger. Os findings da revisão foram
fornecidos pelo prompt; não se inventou conteúdo de uma revisão ausente.

Divergências relevantes do baseline: relatório F04 anterior tinha HEAD de início
diferente, dizia P2/W não aprovados, documentava F seletivo/incondicional, T sem
integrações e perfil com teto ilustrativo 5 em testes. O estado efetivo confirmou
as lacunas; as decisões J1–J5 substituem essas pendências técnicas. O relatório
anterior foi marcado como histórico, preservando seus resultados antigos.

## B — Matriz de requisitos

| Requisito | Implementação/evidência |
|---|---|
| J1 P2/orçamento | `cohort_privacy.p2_profile`, Fractions exatas, teto igual H×F×T; teste `test_p2_real_hft_cohort_cost_exact_no_slack_or_refund`; perfil de produção None |
| J2 W=7, margem +1 | setting técnico 7; `configured_profile` exige 7; SQL first USER, fim exclusivo; testes de fronteira exata, UTC/offset/ano e finalização |
| J3 alternativa C | `quarterly_payload` exige H/F compatíveis e soma H>=G_F; `fallback_interval` nunca retém por ruído F; retângulos inviáveis viram intervalo completo |
| J4 fórmulas | `intensity_gate` e `fallback_gate`, versão `cohort-utility-v1`, Fraction/ceil; limites exatos e parâmetros alterados; notas explicitam margem local H e hipóteses |
| J5 T01 | intervalo sempre emitido para H válido, sem ruído extra; `limited_utility`; API e renderização sem inferir tendência |
| Grupo 1 N2–N6 | fronteira superior/allowlist/gates T, estados permanentes e isolamento do comando; testes reais e mutações isoladas |
| Grupo 2 N1 | seleção independente, scope obrigatório no serializer/OpenAPI, contraexemplo histórico, enumeração exata, H/F ausentes/incompatíveis, ausência de corte por largura |
| Grupo 3 configuração/utilidade | P2 exato, effective_from trimestral em runtime, parser histórico compatível, utilidade exata e Monte Carlo claramente separados |
| Grupo 4 T | publishable_policies, cobertura completa entre meses, revisão/epoch/prazos, mark_deadline dos meses de evento e leitura de releases T v2 para retenção |
| Grupo 5 API/painel/docs | contrato v5 atualizado, v4 preservada, largura real F, avisos, estados sem zero, temas bloqueados, documentação e evidências reproduzíveis |

## C — Findings N1–N6

| Finding | Correção | Testes/evidências |
|---|---|---|
| N1 estatístico F | gate independente H; nenhuma supressão F; fallback matematicamente válido [0,1]; scope condicional obrigatório | `test_original_f_counterexample_corrected_by_independent_selection`, enumeração em `test_cohort_mechanism`, `test_f_gate_only_independent_h_exact_boundary`, validação de scope/OpenAPI; M07, M07-contract, M07-width |
| N2 fronteira superior | primeira USER no início do mês seguinte pertence apenas ao mês seguinte | `test_exact_upper_cohort_boundary_is_disjoint`; M01 |
| N3 escrita T não autorizada | barreiras de código independentes de flag e teste isolado; caminho válido é testado com uma aprovação False por vez | `test_t_isolated_mode_alone_cannot_publish`, `test_t_writer_each_approval_independently_required`; M10b |
| N4 estados permanentes | consumida sem snapshot, definição incompatível, criação posterior ou perfil ainda não efetivo retornam política, sem oráculo privado | `missing_state`, `test_permanent_h_unavailability_not_pending`, `test_future_profile_cannot_make_old_missing_month_pending`, `test_old_observation_window_withheld_without_rewriting`; trimestre incompatível retido |
| N5 isolamento | legado é recusado antes de contabilizar custo desconhecido; cada instituição usa transação durável própria; erros revertidos são agregados, sem payload/exception sensível, e comando termina não zero | `test_command_isolates_legacy_or_invalid_ledger`, `test_command_continues_after_snapshot_exception`, concorrência e falhas reais de commit existentes |
| N6 allowlist | categoria válida na taxonomia mas não autorizada no domínio não contribui | `test_theme_outside_authorized_domain_contributes_nothing`; M09 |

Arquivos centrais: `cohort_privacy.py`, `cohort_reporting.py`, `cohort_api.py`,
`cohort_accounting.py`, `analytics_cohorts.py`, `knowledge_gap_coverage.py` e os
módulos de teste listados em I. O SQL de contribuição já tinha fronteira exclusiva
e allowlist corretas; N2/N6 acrescentam regressões que realmente detectam as mutações.

## D — Mecanismo F

O trimestre soma vetores mensais imutáveis; requer os três H e três F de mesmo
perfil. A seleção usa soma das nove células H>=G_F e condições públicas/operacionais,
sem consultar bruto, somar novo ruído ou consumir ε. Os dois erros de célula F
trimestrais têm raio exato 29 no P2. O retângulo simultâneo é projetado pela razão
A/(A+B), com limites não negativos/arredondamento para fora. Se a projeção não
for informativa, emite [0%,100%]. Todo intervalo passa, mesmo acima de 15 pp.

Para dataset fixado, taxa definida e evento de publicação S com probabilidade
positiva, independência dos ruídos H/F e ausência de seleção operacional baseada
em F dão `P(cobertura_F | S,D)=P(cobertura_F | D)>=.95`. Integridade dos releases,
amostragem correta e essas condições de operação são premissas. `coverage_scope`
obrigatório identifica `conditional_on_publication`. O conjunto completo não
comprova existência de respostas; sem respostas a taxa é indefinida. A interface
e as notas dizem isso sem consultar dados brutos para selecionar a saída.

O contraexemplo original (10,30), q=1/2, continua reproduzido no verificador
histórico, com limite superior condicional antigo <7%. A enumeração corrigida,
com massa omitida explícita em F e seleção trimestral H fatorada usando a massa
exata da soma de nove ruídos (sem truncamento H), dá limite inferior ≥95%.
Intervalos de 15 pp são meta probabilística nos volumes/ρ listados; nunca teto
determinístico. Detalhes e prova estão em `bk-019-f04-statistical-notes.md`.

## E — Perfil e orçamento

| Parâmetro | Valor racional exato |
|---|---|
| q_H | 7408182207/10000000000 |
| q_F | 8187307531/10000000000 |
| q_T | 1243765599/1250000000 |
| exp(B_max) | (10000000000/7408182207) × (10000000000/8187307531) × (1250000000/1243765599)^60 |
| W | 7 dias decorridos + 1 dia de consolidação |
| G_H | ceil(r_H,cell,95 × (23/20) / (1/20)) = 230 |
| G_F | ceil(2×29×(5/4)/((3/20)×(4/5))) = 605 |

ε total informativo ≈0,7999999995071667. O teto é a Fraction H×F×T, exatamente;
nenhum float ou aproximação decimal faz accounting. Os testes executam as três
famílias reais de teste com esse teto, verificam igualdade exata, composição
paralela e ausência de redraw/refund após apagar snapshots. Os testes de
24/60/120 meses, legacy interlocks, concorrência, TRUNCATE/UPDATE/DELETE e
rollback/commit continuam preservados.

`rho_min=.8` é hipótese de utilidade. A margem H=23/20 é uma calibração explícita
local, testada em N=250, pois a fórmula original completa do estudo não está no
checkout. Não é uma garantia simultânea do erro de proporções. O relatório de
utilidade lista os cenários e permite revisão dessa escolha técnica. Produção
continua sem perfil; P1/P3/ceiling=5 sobrevivem apenas como fixtures históricas
comparativas e de regressão, nunca como configuração runtime instalada.

## F — Mecanismo T

Contribuições existentes 60//k, L1=60 e limiar trimestral exato de 1640 no P2
preservados. Limite familiar de falso positivo para cinco entradas zero
≈0,009997114083780263, distinto do erro do classificador.

Concluídas integrações de políticas autorizadas, cobertura operacional de todo
`[início da coorte, fechamento+W)` (inclui próximo mês), epoch/revisão e prazos
públicos. Diagnósticos/falhas/marcas privadas não definem disponibilidade. Testes
com e sem tráfego/falhas privadas exigem sucesso efetivo do writer em ambos.

mark_deadline abrange ambos os meses de evento potenciais; public_deadline também
considera releases T v2 imutáveis, mesmo após exclusão de snapshot. Prazos
monotônicos, mudanças posteriores de política, cleanup e não ressurreição são
testados. Apenas KnowledgeGapMark é apagada; nada amplia retenção de Conversation,
Message ou Feedback. Inserção falha reverte ledger, snapshot e prazos.

Continuam False: COHORT_RELEASE_APPROVED, THEMATIC_COHORT_COVERAGE_APPROVED e
aprovações de classificador/privacidade/liberação. Flags de produção e captura
False, domínios vazios. Testes simulam aprovações em banco `test_*`; a API ainda
retém T mesmo nesses cenários. F05 precisa validar classificador, taxonomia,
domínios e qualidade/cobertura; F04 não concede aprovação temática de produto.

## G — API e frontend

V5 exige `coverage_scope` quando há `coverage_percent` no serializer e no OpenAPI
3.0 (`allOf/oneOf`). T01 adiciona `limited_utility` e escopo incondicional; F
adiciona `width_bp`, escopo condicional e permite intervalos largos. Falha interna
de contrato resulta em 503 genérico. Consulta inválida continua 400.

Estados permanentes não ficam pendentes; insuficiência protegida não vira zero.
Mês de coorte, trimestre e mês de Feedback continuam distintos. GET/HEAD não
escrevem dados de negócio; autenticação, RBAC, throttle, no-store e tenant estão
preservados. Feedback autorizado permanece fora deste mecanismo.

Renderer v5 mostra intensidade por Conversation, conversas respondidas com ≥1
fallback, largura real e meta probabilística, aviso T01 e limitação do intervalo
não informativo. Usa textContent/DOM, sem botão de publicação ou temas liberados.
Endpoint/painel padrão v4 permanece compatível; renderer v5 está preparado e
verificado via Node e Chrome. Snapshots v2 anteriores são apenas verificados e
pós-processados das células protegidas; v1 permanece intacto.

## H — Testes e verificações

Ambiente: venv Windows Python 3.13.15; PostgreSQL 18.6 com pgvector 0.8.7 no
container dedicado `clarus-bk012-postgres`, porta 55432. Docker Desktop e somente
o container dedicado foram iniciados. Não se usou PostgreSQL nativo nem SQLite.
Launcher externo existente `C:\Users\gabri_fe0vgg3\AppData\Local\Temp\clarus-f04-run.py`
(abaixo, prefixo **P**) seleciona `clarus_f04_verification` e o pytest usa
`test_clarus_f04_verification`; credenciais ficam em memória. Chrome usa sua base
própria descartável. Não houve conexão/migration/publicação de produção.

Prefixo **P**: `venv/Scripts/python.exe <launcher>`.

| Comando/verificação | Resultado |
|---|---|
| P `--setup` | PostgreSQL 18.6, pgvector 0.8.7, base exclusiva confirmados |
| P `-m pytest <oito módulos test_cohort + regressão captura> --reuse-db -q --tb=short` | 145 passed, 57,20 s; rodada focada final anterior aos últimos casos adicionais |
| P `-m pytest <oito módulos test_cohort + regressão captura + test_jobs_integration> -m '' --reuse-db -q --tb=short -rs` | **148 passed, 1 skipped, 60,50 s**; inclui casos finais de janela antiga, F legado e retenção |
| P `-m pytest backend/tests/test_cohort_mechanism.py -q --tb=short` | **31 passed, 0,59 s**; inclui fatoração com soma trimestral H de nove ruídos exata |
| P `-m pytest -m '' --reuse-db -q --tb=short` inicial | 2206 passed, 1 failed (expectativa antiga de metadata), 1 skipped, 365,68 s; falha corrigida e verificada |
| P `-m pytest -m '' --reuse-db -q --tb=short` novamente | **2211 passed, 1 skipped, 350,03 s**; sem falhas |
| Node `--test --test-timeout=30000 backend/tests/js/*.test.mjs` | 218 passed, 0 failed, 0 skipped |
| P `backend/tests/panel_browser_server.py` + Node `backend/tests/js/panel-browser-smoke.mjs` | Chrome real: 58 passed, 0 failed, inclusive F amplo/T01/CSP; servidor encerrado e base descartada |
| `python -m ruff check .` | All checks passed |
| `python -m ruff format --check .` | 280 arquivos formatados |
| P `backend/manage.py check` | 0 issues, 0 silenced |
| P `backend/manage.py makemigrations --check --dry-run` | No changes detected |
| P `backend/manage.py spectacular --validate --fail-on-warn --file <temp>` | Exit 0, sem warnings; contrato v5 separado do v4 |
| `python -m pip check` | No broken requirements found |
| `git diff --check` | Exit 0 |
| P `-m tests.cohort_closure_utility > docs/bk-019-f04-closure-utility.json` | Concluído; 20000 repetições por cenário e parâmetros/bounds exatos |

O opt-in Redis foi incluído por `-m ''` e pulado porque
`CLARUS_INTEGRATION_BROKER_URL is not configured`. Não há broker dedicado
configurado para esse teste; processamento Celery via worker/Redis real continua
não validado. Isso não substitui nem pula os testes reais PostgreSQL de coortes,
concorrência/transações, ledger, releases legados, retenção, API e migrations.
Não se afirma validação de SMTP externo, leitor de tela ou deployment.
Nenhum cliente/chamada OpenAI real foi permitido (fixture global e smoke com
providers mockados, chave vazia); não houve publicação real de produção.

Mutações efetivamente executadas por `venv/Scripts/python.exe backend/tests/cohort_mutations.py <launcher>`:

| Mutação equivalente em cópia isolada | Resultado |
|---|---|
| M01 `first_user__lt` → `__lte` | 1 failed, fronteira duplicada detectada |
| M07 retirar scope do resultado F | 8 failed, 4 passed; scope ausente detectado |
| M09 aceitar toda categoria no domínio | 1 failed; peso 30/30 indevido detectado |
| M10b ignorar bloco de aprovações T | 5 failed; cada barreira testada |
| M07-contract retirar validação de cobertura | 2 failed; contrato obrigatório detectado |
| M07-width reintroduzir corte de 1500 bp | 6 failed, 6 passed; seleção residual detectada |

Todos os subprocessos terminaram exit 1 por asserções/KeyError pertinentes, não
por falha de coleção/infraestrutura. Artefato completo:
`bk-019-f04-closure-mutations.json`. Fontes principais nunca foram mutados. O
primeiro classificador do harness procurava literalmente “AssertionError” e não
reconheceu asserções reescritas do pytest para M01/M09; foi corrigido e todas as
mutações foram executadas novamente. Não se contou essa falha do harness como
mutação sobrevivente ou como aprovação sem execução.

Utilidade: artefato com seed=19004 e 20000 repetições/cenário em
`bk-019-f04-closure-utility.json`; testes usam 12000. Pior p95 H observado 4,91 pp
(4,74 pp entre publicados); menor fração F com largura≤15 pp 98,675%; menor
cobertura F condicional empírica ≈98,6486%. São resultados dos cenários listados,
com erro amostral; não são provas universais. Cobertura T01, retângulo F e limite
familiar T são verificados por distribuição/racionais exatos separadamente.

Falhas intermediárias corrigidas: quatro fixtures tentavam editar histórico
operacional já imutável (agora criam os cenários antes da certificação); formatação
da enorme Fraction T excedia o limite Python de dígitos (artefato usa fórmula
exata + decimal informativo); um teste histórico esperava metadata prospectiva
vazia apesar da nova W=7 (agora confere primeira USER real). Nada disso foi
relatado como aprovação antes de corrigir/executar novamente.

## I — Arquivos alterados e migrations

Inventário completo: 30 arquivos (9 criados, 21 modificados); nenhum removido.

| Arquivo | Estado |
|---|---|
| `backend/apps/conversations/knowledge_gap_coverage.py` | Modificado |
| `backend/apps/institutions/cohort_accounting.py` | Modificado |
| `backend/apps/institutions/cohort_api.py` | Modificado |
| `backend/apps/institutions/cohort_legacy.py` | Criado |
| `backend/apps/institutions/cohort_privacy.py` | Modificado |
| `backend/apps/institutions/cohort_reporting.py` | Modificado |
| `backend/apps/institutions/management/commands/analytics_cohorts.py` | Modificado |
| `backend/apps/web/static/web/js/panel/cohort-render.js` | Modificado |
| `backend/config/settings/base.py` | Modificado |
| `backend/tests/cohort_closure_utility.py` | Criado |
| `backend/tests/cohort_mutations.py` | Criado |
| `backend/tests/cohort_privacy_fixtures.py` | Modificado |
| `backend/tests/cohort_utility.py` | Modificado |
| `backend/tests/js/panel-browser-smoke.mjs` | Modificado |
| `backend/tests/js/panel-cohort-analytics.test.mjs` | Modificado |
| `backend/tests/test_cohort_accounting.py` | Modificado |
| `backend/tests/test_cohort_api.py` | Modificado |
| `backend/tests/test_cohort_closure.py` | Criado |
| `backend/tests/test_cohort_closure_utility.py` | Criado |
| `backend/tests/test_cohort_inputs.py` | Modificado |
| `backend/tests/test_cohort_mechanism.py` | Modificado |
| `backend/tests/test_cohort_publication.py` | Modificado |
| `backend/tests/test_knowledge_gaps.py` | Modificado |
| `docs/analytics-disclosure-decision.md` | Modificado |
| `docs/architecture/api.md` | Modificado |
| `docs/bk-019-f04-closure-mutations.json` | Criado |
| `docs/bk-019-f04-closure-report.md` | Criado |
| `docs/bk-019-f04-closure-utility.json` | Criado |
| `docs/bk-019-f04-implementation-report.md` | Modificado |
| `docs/bk-019-f04-statistical-notes.md` | Criado |

Nenhum model ou migration foi criado/editado. Migrations legadas/additivas existentes são
exercitadas em bancos descartáveis; não se assume produção vazia.

## J — Riscos e pendências

- F05: validação independente de classificador, taxonomia, domínios e qualidade;
  aprovações temáticas permanecem falsas. Dependência de produto, não integração
  técnica faltante escondida.
- F06–F08: demais aceitações e dependências posteriores do BK-019; nenhum aceite
  foi inferido por esta execução. Auditoria real de legado, roles/DDL, permissões,
  decisão D10, riscos auxiliares de Feedback e operação/scheduler de retenção
  permanecem pré-requisitos de produção.
- Estudo/backlog original completo e relatório F03 autônomo ausentes do checkout:
  decisões explícitas do prompt, código e evidências locais orientaram o fechamento.
  Margem matemática H e cenários de utilidade foram explicitados para revisão;
  nenhuma simulação certifica distribuições institucionais arbitrárias.
- Person-level/privacy end-to-end não oferecidas. Clipping temporal subconta
  conversas longas; ρ≥.8 não é garantido nos dados reais. Intervalos completos
  são pouco informativos e não provam que houve respostas.
- Ambiente de teste e simulações não autorizam perfil/produção. Histórico real
  não foi auditado. Nenhum job ou deployment de produção foi criado.

## K — Git

Branch preservada: `feat/bk-019-product-analytcs`.
HEAD inicial e final confirmado: `84351c9d7d3f850b9ad598c45aab1c4ca7f6804d`.
Árvore inicialmente limpa; apenas alterações desta execução no inventário final.
Nenhum commit, push, merge, PR, rebase, amend, reset ou reescrita de histórico.
Mudanças permanecem sem stage para organização/revisão pelo Claude Code.

## L — Veredito

| Dimensão | Veredito |
|---|---|
| F04 technical implementation | Concluída para revisão independente, sem autorização de produção |
| N1 statistical fix | Resolvida: seleção por H independente, retângulo sempre emitido, cobertura condicional qualificada |
| H/F/T functionality | H/F concluídos; infraestrutura T concluída/testada, divulgação T bloqueada até F05 |
| Mathematical privacy for stated scope | Preservada para add/remove por Conversation sob as premissas documentadas, com B_max racional exato; não é garantia por pessoa/produto inteiro |
| Test and regression status | Backend completo, Node, Chrome e verificações aprovados; opt-in Redis skipped por ausência de broker; rodada focada adicional registrada em H |
| Readiness for independent Claude review | Pronta; evidências, margem H explícita, hipóteses e working tree disponíveis; revisão independente ainda não realizada |
| Production release status | **DISABLED / NÃO AUTORIZADA**; perfil None, flags/aprovações False, domínios vazios; F05–F08 e auditorias/autorizações pendentes |
