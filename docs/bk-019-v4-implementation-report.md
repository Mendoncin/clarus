# BK-019 v4 — relatório de implementação e verificação

> Registro histórico da entrega inicial. A remediação [N2](bk-019-n2-remediation-report.md)
> substitui o classificador v1, sua avaliação local e as regras atuais de liberação
> temática. Os resultados abaixo não constituem validação do classificador atual.

Data: 2026-11-02. Relatório de código local; **não autoriza divulgação sensível em
produção**. A direção funcional está **APPROVED**; os parâmetros são **PROPOSED**;
as propriedades abaixo têm evidências **VERIFIED**; riscos e liberações indicados
permanecem **PENDING**. Não há alegação de anonimato ou privacidade diferencial.

## A. Implementation Summary

Implementados Analytics v4 com grupos Utilização/Qualidade/Conhecimento, API mensal,
publicação imutável protegida, supressão/faixas/intervalos aproximados e captura
real de lacunas no turno compartilhado por Chat, Widget e Integration. Feedback
mantém o estado atual e seu próprio denominador, fora do snapshot. O relatório
operacional BK-017 e o resumo BK-018 mantêm seus contratos.

A divulgação sensível depende de flags backend desligadas e bloqueios de código
que permanecem `False`. Com a política fechada não há cálculo nem persistência de
publicações sensíveis. Captura derivada de categorias permanece interna, sem
perguntas, textos de resposta, usuário ou sessão duplicados. Somente o modo
isolado de teste exercita publicação autorizada nesta entrega.

A retomada após desligamento preservou os arquivos válidos e confirmou sintaxe,
diffs e migrations completas, sem reiniciar o trabalho. S0 (reconciliação/política),
S1 (divulgação), S2 (backend/snapshot/API), S3 (painel), S4 (captura) e S5
(publicação temática protegida) têm implementação. Na retomada faltavam fechar a
regressão e o relatório; não havia etapa funcional inteiramente por começar.

Foram corrigidos os problemas encontrados na regressão: resultados mínimos de
RAG sem `status` continuam compatíveis; o teste de downgrade restaura as tabelas
dependentes antes de usar o coletor de exclusão do ORM atual. Migrations antigas
não foram alteradas. Um teste adversarial usa volume fora da zona adicional de
supressão para evitar expectativa incorreta dependente do deslocamento HMAC.

## B. Requirement Matrix

| Task | Status | Implementação/evidência e limite |
|---|---|---|
| BK-019-T01 | IMPLEMENTED BUT RELEASE-GATED | Primeira USER persistida de todo o histórico; vazias/ASSISTANT-only não contam; mês UTC e isolamento testados. |
| BK-019-T02 | IMPLEMENTED BUT RELEASE-GATED | USER+ASSISTANT por created_at; total único em faixa; falha técnica não cria ASSISTANT. |
| BK-019-T03 | IMPLEMENTED AND VERIFIED | Feedback positivo/negativo/total e proporções preservados; mês de criação, estado atual, sem histórico inventado. |
| BK-019-T04 | IMPLEMENTED BUT RELEASE-GATED | Regra compartilhada Python/SQL; denominador ASSISTANT; piso 100, intervalos aproximados de 5 pp. |
| BK-019-T05 | IMPLEMENTED BUT RELEASE-GATED | Captura/classificação/persistência/deduplicação/recorrência/retenção reais; qualidade em conjunto aprovado e liberação temática pendentes. |
| BK-019-T06 | IMPLEMENTED AND VERIFIED | month exclusivo, meses completos UTC, calendário independente de atividade; rejeição do contrato anterior; BK-017 preservado. |
| BK-019-T07 | IMPLEMENTED AND VERIFIED | Três grupos, seletor mensal, estados distintos, segurança textual, respostas atrasadas, foco e responsividade. Valores sensíveis seguem gateados. |
| BK-019-T08 | IMPLEMENTED AND VERIFIED | RBAC, isolamento direto nas consultas, supressão/allowlists e testes adversariais. Não significa eliminação de inferência nem solução de D10. |

## C. Privacy Decision Matrix

| D | Decisão de trabalho e mecanismo | Proteção verificada | Risco residual | Aprovação ainda necessária |
|---|---|---|---|---|
| D1 | HMAC-SHA256 por chave/instituição/mês/métrica/política; offsets estáveis; política versionada; chave ausente fecha o gate. | Repetição estável, separação de domínios, snapshots imutáveis e ausência de bruto. Testes também mostram transições observáveis. | Fronteiras, pisos rígidos, contribuições conhecidas e composição persistem; não é DP. | Aceitação fundamentada da mitigação, parâmetros e riscos antes de liberar. |
| D2 | Piso 30 e seis faixas; denominador mínimo 100; intervalos 5 pp; jitter configurável e fingerprint da política. | Todas as fronteiras, 29/30 e 99/100; intervalos explícitos; terminal [95%,100%]. | Elegibilidade também revela predicado; aproximação pode atravessar faixa do valor real. | Faixas/pisos/deslocamentos continuam PROPOSED. |
| D3 | Total persistido USER+ASSISTANT; uma única faixa. | Papéis não são separados; falhas técnicas e limites UTC cobertos; sem denominador público. | Relação entre mensagens, conversas, Feedback e canais auxiliares pode restringir hipóteses. | Avaliar composição na revisão de atividade; direção da métrica já aprovada. |
| D4 | Feedback atual por created_at, fora do snapshot; mesmo arredondamento/denominador da v3. | Edições alteram o mês original; não avaliado não entra no denominador; BK-017 preservado. | Feedback exato/comentários/IDs autorizados podem compor inferências. | Sem nova aprovação para preservar BK-017; avaliar seu uso auxiliar na liberação v4. |
| D5 | Apenas month UTC completo; sete dias de consolidação; sem Assistant, janela móvel ou acumulado. | Filtros incompatíveis/repetidos rejeitados; meses vêm do calendário/implantação, não de mensagens. | Meses disjuntos ainda permitem comparação com conhecimento externo. | Confirmar calendário inicial e política de divulgação temporal para lançamento. |
| D6 | Taxonomia v1 de cinco intenções amplas, revisada por código; unknown para insegurança/ambiguidade. | Sem keywords institucionais, LLM, embeddings, filas ou texto no registro derivado. | Vocabulário restrito, linguagem implícita e falsos positivos/negativos. | Aprovar taxonomia e conjunto de avaliação; local sintético não equivale a aprovado. |
| D7 | Exclusões lexicais conservadoras; categorias fixas; nenhum drilldown, trecho ou busca privada. | Casos sensíveis do corpus resultam em unknown; categorias livres não existem. | Exclusões não cobrem todos os contextos sensíveis, especialmente instituições especializadas. | Revisão de sensibilidade e salvaguardas temáticas antes de desbloquear. |
| D8 | Limpeza idempotente até 30 dias após publicação; preserva inéditos e fontes; cobertura invalidada após descarte. | Deadline, reexecução, meses sem publicação e preservação de Conversation/Message testados. | Meses nunca publicados podem acumular dados derivados; execução depende de operação. | Duração definitiva, tratamento de períodos permanentemente retidos e rotina operacional. |
| D9 | ≥10 conversas distintas mais supressão HMAC; somente recurring, ordem alfabética; sem unknown/outros/residual/total. | Deduplicação, temas raros/estrangeiros, fronteiras, ausência de residual e pipeline de captura→API testados. | Piso/fronteira ainda observável; qualidade só demonstrada em corpus local não aprovado. | Publicação temática, corpus aprovado e precisão ≥90% nele permanecem pendentes. |
| D10 | Inventário localizado e proposta UUIDv4/API versionada; nenhuma migração global neste épico. | Analytics não cria novos IDs individuais; teste registra `message` inteiro preexistente no Feedback. | Chat/Widget/Integration/Feedback continuam emitindo sequências globais. | BLOCKING: solução ou decisão formal fundamentada antes de divulgar dados sensíveis. |

Ver [política detalhada](analytics-disclosure-decision.md) e
[inventário/proposta D10](architecture/public-identifiers-proposal.md).

## D. Files Changed

A lista completa de arquivos de trabalho consta ao fim deste relatório. Principais
adições: `disclosure.py`, `monthly.py`, `knowledge_gaps.py`, comando
`analytics_monthly`, testes v4/concorrência/classificação e proposta D10.

Migrations novas (sem duplicação nem alteração do histórico existente):

- `institutions/0002_analyticsmonthlypublication.py`: publicação mensal e unicidade.
- `conversations/0005_knowledgegapcaptureepoch_knowledgegapcoveragefailure_and_more.py`:
  marcas, cobertura, unicidades, índice institucional/mês e epoch da taxonomia v1.

Migrations aplicadas nos testes, inclusive evolução populada e regressão de
histórico. Não foram aplicadas por este trabalho a um banco de produção.

## E. API Contract

`GET /api/institution/analytics/?month=2026-10`. Somente month; sem parâmetro,
último elegível do calendário (último fechado enquanto nenhum é elegível).
`definitions_version=4`; política inclui fingerprint dos parâmetros e key ID.
400 para mês inválido/incompleto/futuro e filtros v3; 404 antes do início do suporte;
401/403/429 preservados; 503 seguro em erro operacional. `private, no-store` em
respostas e erros. Disponível a partir do oitavo dia do mês seguinte.

Exemplo sintético com flags desligadas, antes da primeira elegibilidade:

```json
{
  "definitions_version": 4,
  "policy_version": "v4-proposed-1-<parameter-digest>",
  "month": "2026-10",
  "available_months": [],
  "publication": {"state": "withheld_by_policy"},
  "utilization": {
    "conversations_started": {"state": "withheld_by_policy"},
    "messages": {"state": "withheld_by_policy"}
  },
  "quality": {
    "feedback_semantics": "current_state_by_created_at",
    "feedback": {"positive": 0, "negative": 0, "total": 0, "positive_rate": null, "negative_rate": null},
    "fallback": {"state": "withheld_by_policy"}
  },
  "knowledge": {"state": "withheld_by_policy", "taxonomy_version": 1, "coverage": "partial", "themes": []}
}
```

Com flags ligadas **somente no modo isolado permitido**, um mês elegível tem
`publication.state=published` e `published_at`; utilização pode ser
`{state:band,code:100_249,approximate:true}`; fallback pode ser
`{state:interval,lower_percent:10,upper_percent:15,upper_inclusive:false,approximate:true}`.
Temas elegíveis são `{category:deadlines,state:recurring}`. Sem autorização,
mesmo flags True não vencem os bloqueios de código em produção. Chave ausente ou
curta retém a divulgação. Os grupos têm gates independentes; ativar outro depois
não reescreve snapshot. Política incompatível na mesma definição fica retida.

Estados sem valores: insufficient_data, not_consolidated, not_classified e
withheld_by_policy. null somente preserva a proporção indefinida de Feedback sem
avaliações; não representa supressão de atividade. [Contrato completo](architecture/api.md#bk-019-analytics-v4).

## F. T05 Classification

Categorias: Canais de atendimento, Documentação exigida, Prazos, Procedimentos,
Requisitos; unknown nunca publicado. Regras locais com normalização, exclusões e
uma correspondência inequívoca. Captura da pergunta em memória na transação da
resposta, com savepoint; primeira USER continua independente da classificação.
Não se associa histórico por ordenação/proximidade. Marcas são dados derivados
potencialmente pessoais pela FK Conversation, sem Admin ou endpoint individual.

Corpus sintético local: **45 casos, 26 predições publicáveis, 25 corretas, precisão
96,15%, cobertura 57,78%, recall 96,15%**. Um falso positivo e um falso negativo
conhecidos são mantidos como limites explícitos. O corpus **não foi aprovado pelo
produto**; a exigência de precisão em conjunto aprovado permanece pendente.
Cobertura temática histórica não é inventada. Epoch, mês parcial, falhas e descarte
impedem classificação publicável onde não há cobertura. A interface sempre avisa
cobertura parcial. Falhas simultâneas de armazenamento exigem monitoramento e
invalidação operacional, sem prometer captura infalível. [Regras/avaliação](architecture/knowledge-gap-categories-proposal.md).

## G. Tests and Verification

Resultados finais reais, após retomada e correções:

| Verificação | Comando executado (prefixo explicado abaixo) | Resultado |
|---|---|---|
| pytest focado ampliado | `python3 /tmp/clarus-run.py -m pytest` nos arquivos v4, classificação, Analytics/OpenAPI, Integration/migrações, sessão, Widget e Feedback, com `-q` | **515 passed**, 66,66 s. |
| pytest completo padrão | `python3 /tmp/clarus-run.py -m pytest -q` | **1609 passed, 1 deselected**, 235,34 s. O excluído é o opt-in Redis. |
| Opt-in Redis/Celery | `CLARUS_INTEGRATION_BROKER_URL=redis://127.0.0.1:56379/15 python3 /tmp/clarus-run.py -m pytest backend/tests/test_jobs_integration.py -m integration -q` | **1 passed, 1 deselected**, 4,39 s. Instância temporária dedicada removida depois. |
| Node | `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | **206 passed, 0 failed**. |
| Chrome | `node.exe backend/tests/js/panel-browser-smoke.mjs` com `panel_browser_server.py` | **55 passed, 0 failed**; 1366/390/375/320 px, foco, CSP, estados, RBAC e isolamento. Fixture encerrada depois. |
| Ruff lint | `venv/Scripts/python.exe -m ruff check .` | **All checks passed**. |
| Ruff formato | `venv/Scripts/python.exe -m ruff format --check .` | **214 files already formatted**. |
| Django | `python3 /tmp/clarus-run.py backend/manage.py check` | **No issues (0 silenced)**. |
| Migrations | `python3 /tmp/clarus-run.py backend/manage.py makemigrations --check --dry-run` | **No changes detected**. |
| OpenAPI | `python3 /tmp/clarus-run.py backend/manage.py spectacular --validate --fail-on-warn --file backend/.v4-schema-temp.yaml` | **Exit 0**, sem warnings; schema temporário removido. Validação também consta em pytest. |
| Integridade do diff | `git -c core.safecrlf=false diff --check` | **Exit 0**. |

Os cinco casos adicionais de integração captura→publicação, erro SQL em savepoint,
gates independentes e recusa de tokens válidos Widget/Integration foram incluídos
na suíte completa final. A rodada focada anterior não é usada para afirmar que esses novos casos já tinham sido executados.
Logs desta execução estão em `/tmp/clarus-v4-resumed-focused.log`,
`/tmp/clarus-v4-full-final2.log`, `/tmp/clarus-v4-node.log`,
`/tmp/clarus-v4-browser-final.log`, `/tmp/clarus-v4-redis.log` e
`/tmp/clarus-v4-openapi.log` (artefatos temporários locais, não versionados).

A execução usa o venv Windows existente e PostgreSQL/pgvector 18 do contêiner local
`clarus-bk012-postgres` (porta local 55432), com bancos `test_*`. Um wrapper
temporário em `/tmp/clarus-run.py` apenas fornece a configuração isolada; não altera
`.env` nem imprime credenciais. Docker precisou ser iniciado após o desligamento.
Node/Chrome usam executáveis Windows existentes. Não foram feitas chamadas reais
à OpenAI: pytest bloqueia construtores e usa RAG/provedores falsos; smoke usa RAG
falso, processamento simulado e e-mail em memória. SMTP externo e leitor de tela
não foram testados. O teste Redis opt-in foi executado separadamente da suíte padrão, em contêiner
temporário, sem persistência e sem nova infraestrutura do produto.

A primeira regressão completa anterior à interrupção apresentou falhas; elas não
são declaradas sucesso. As correções e os resultados finais repetidos acima são
a evidência para esta entrega. Falhas de caminho temporário do OpenAPI no Windows
foram corrigidas usando arquivo temporário relativo, removido após validação.

## H. Security Findings

| Severidade | Achado | Situação |
|---|---|---|
| BLOCKING | D10: IDs globais sequenciais em APIs preexistentes. | Inventário/proposta entregues; não resolvido nem aceito. Locks v4 permanecem fechados. |
| BLOCKING | D1/D9: risco residual de fronteiras/composição e publicação temática sem avaliação aprovada. | Mecanismos implementados/testados, aprovação não presumida. |
| HIGH | Exclusões lexicais não demonstram ausência de temas sensíveis em uso real. | Corpus local e limitações registrados; gate temático fechado. |
| HIGH | Contas controladas, canais anônimos e Feedback exato podem fornecer conhecimento auxiliar. | Snapshots/faixas mitigam parcialmente; não eliminam inferência. |
| MEDIUM | Meses nunca publicados retêm marcas derivadas para consolidação; limpeza depende da operação. | Documentado; requer decisão para períodos permanentemente retidos e rotina de execução. |
| MEDIUM | Falha simultânea de captura e marcador de cobertura não oferece garantia operacional completa. | Savepoints e logs fixos sem texto/IDs; release exige revisão da continuidade de captura. |
| LOW | Mudanças futuras de chave/política/definição podem compor publicações. | Imutabilidade, fingerprint e retenção por incompatibilidade; procedimento exige versionamento/revisão. |

## I. Release Readiness

- **Technical readiness:** implementação revisável com migrations e verificações
  acima; pronta para revisão técnica, com limitações operacionais explicitadas.
- **Product scope completion:** T01–T08 possuem implementações reais; não se reduz
  T05 a contador de fallback. Qualificação temática em corpus aprovado e liberação
  não são declaradas concluídas.
- **Privacy readiness:** **PENDING**. Parâmetros e mecanismos não equivalem a
  aprovação; riscos de inferência e D10 continuam abertos.
- **Production release readiness:** **NÃO LIBERADA para divulgação sensível**.
  Flags e locks continuam False. Preservar Feedback não autoriza liberar atividade
  ou temas; implantação futura deve seguir revisão/migrations normais.

## J. Remaining Decisions

1. **D10:** aprovar e executar evolução para IDs opacos com compatibilidade
   delimitada, ou decisão formal fundamentada. Recomenda-se UUIDv4, APIs
   versionadas e encerramento da emissão/resolução pública de inteiros.
2. **D1/D2/D5:** validar fronteiras, pisos, jitter, calendário inicial e composição
   entre métricas/meses/versões antes de remover lock de atividade. Recomenda-se
   manter bloqueado até revisão adversarial e decisão registrada.
3. **D6/D7/D9:** aprovar corpus representativo e revisão de sensibilidade por
   operadores; demonstrar ≥90% entre publicáveis nele. Recomenda-se manter gate
   temático fechado, sem tratar o resultado sintético como aprovação.
4. **D8:** confirmar duração final e descarte de meses permanentemente retidos;
   definir execução/monitoramento da limpeza e continuidade de captura. Não
   introduzir retenção retroativa de Conversation/Message neste épico.
5. **Liberação:** registrar decisão e responsáveis, revisar segurança conjunta e
   alterar locks/flags somente em mudança posterior explicitamente autorizada.

## K. Git State

Branch `feat/bk-019-product-analytcs`; HEAD inicial e final `df5b12d`. Alterações
locais permanecem sem commit para revisão posterior pelo Claude. Nenhum commit,
push, PR, merge, rebase, amend ou reescrita de histórico foi feito. Não há flags
sensíveis ativadas para produção. `git diff --check` está incluído na verificação.

Estado final: **24 arquivos rastreados modificados + 13 arquivos novos
não rastreados = 37 arquivos**. Diff rastreado: 1056 linhas adicionadas,
1272 removidas; arquivos novos aparecem separadamente no `git status` e na lista
abaixo, pois `git diff --stat` não inclui untracked. Nenhum arquivo foi staged.

### Lista completa dos arquivos criados/modificados

- `README.md`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/conversations/migrations/0005_knowledgegapcaptureepoch_knowledgegapcoveragefailure_and_more.py`
- `backend/apps/conversations/models.py`
- `backend/apps/conversations/turns.py`
- `backend/apps/institutions/analytics.py`
- `backend/apps/institutions/disclosure.py`
- `backend/apps/institutions/management/__init__.py`
- `backend/apps/institutions/management/commands/__init__.py`
- `backend/apps/institutions/management/commands/analytics_monthly.py`
- `backend/apps/institutions/migrations/0002_analyticsmonthlypublication.py`
- `backend/apps/institutions/models.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/web/static/web/js/panel/api.js`
- `backend/apps/web/static/web/js/panel/controller.js`
- `backend/apps/web/static/web/js/panel/main.js`
- `backend/apps/web/static/web/js/panel/render.js`
- `backend/apps/web/static/web/js/panel/state.js`
- `backend/apps/web/templates/web/panel.html`
- `backend/config/settings/base.py`
- `backend/tests/js/panel-analytics.test.mjs`
- `backend/tests/js/panel-browser-smoke.mjs`
- `backend/tests/panel_browser_server.py`
- `backend/tests/test_analytics_v4.py`
- `backend/tests/test_analytics_v4_concurrency.py`
- `backend/tests/test_institution_activity_analytics.py`
- `backend/tests/test_institution_analytics.py`
- `backend/tests/test_institution_analytics_openapi.py`
- `backend/tests/test_integration_migrations.py`
- `backend/tests/test_knowledge_gaps.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/api.md`
- `docs/architecture/conversations.md`
- `docs/architecture/knowledge-gap-categories-proposal.md`
- `docs/architecture/public-identifiers-proposal.md`
- `docs/bk-019-v4-implementation-report.md`
- `docs/institutional-administration.md`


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
