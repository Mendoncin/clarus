# BK-019-F08 — aceitação integrada e governança

D-N1(a) está aprovada pelo proprietário do produto no briefing vinculante desta
implementação. A revisão independente final da F08 ainda não ocorreu. Não existe
ambiente de produção do Clarus. Risco documentado **não é risco formalmente aceito**.

## A. Escopo e autoridade

F08 conclui a integração mínima: contrato canônico, retirada de escrita v4, painel,
E2E, documentação, regressão e preparação da revisão independente. Não altera
matemática DP, migrations, ledger, gramática ou protocolos F05–F07 para facilitar
testes. Não instala operação real nem libera divulgação.

A [reconciliação anterior às mudanças](bk-019-f08-reconciliation.md) registra
baseline, fontes encontradas e matriz estado/lacuna/correção. Precedência:
requisitos originais verificáveis; D-N1(a); decisões explícitas F01–F07; código;
pré-análise integral se disponível; evidências históricas; recomendações.
O backlog original, critérios oficiais integrais F08 e pré-análise integral do
Claude não foram localizados. O veredito A e a aprovação técnica F01–F07 são
informados pelo briefing; não foram fabricados relatórios independentes.
A matriz AC-F08-01–20 abaixo vem **do briefing vinculante**, enquanto a divisão
T01–T08 é reconstruída. Esta distinção não pode ser removida na revisão.

## B. D-N1(a): contrato final

- **v5 canônica:** `GET /api/institution/analytics/cohorts/`, consumida pelo painel.
- H, F e T são famílias protegidas. Canonicalidade não autoriza publicá-las.
- v4: `GET|HEAD /api/institution/analytics/`, somente leitura histórica com
  permissões, compatibilidade e gates de leitura existentes preservados.
- `monthly.publish_month` e o writer inferior `privacy_accounting.reserve_release`
  retornam `None` incondicionalmente. Sem consulta, ruído, reserva, snapshot,
  intent externo ou efeito de retenção por chamada direta recusada.
- CLI, serviços, tarefas antigas e lote passam pelo writer retirado. O comando
  antigo ainda limpa retenção de forma independente e informa a retirada.
- Não existe `ENABLE_V4_PUBLICATION`, force, rollback flag, exceção configurável,
  endpoint de liberação ou fallback de v5 para v4.
- Snapshots, releases, charges e representações históricas não são convertidos,
  apagados, reamostrados ou recalculados. O guard inferior não cria intent quando
  a reserva v4 é recusada.
- Histórico v4 incompatível continua bloqueando v5, inclusive em outros meses.
  Uma futura decisão operacional específica é necessária; F08 não inventa
  composição retroativa, refund, reset ou migração automática.
- Futuras publicações v5 exigem todos os gates técnicos, perfil aprovado e
  autorização operacional/humana. D-N1(a) decide o contrato, não essas condições.

## C. Tasks reconstruídas

| Task | Origem disponível | Entrega F08 | Evidência |
|---|---|---|---|
| T01 | Briefing: formalização canônica | D-N1(a), endpoints, escopo e limites | B; README; OpenAPI |
| T02 | Briefing: integração real | E2E-1/2/3, PostgreSQL e protocolo v2 | test_f08_acceptance.py; E |
| T03 | Briefing usa T03 para writer e painel | retirada de ambos os writers v4; painel/renderer v5 | monthly.py; privacy_accounting.py; panel/*.js |
| T04 | Briefing: correção documental | README, OpenAPI, F06/D10 e runbooks | notas de supersessão; relatório |
| T05 | Briefing: governança | este registro, riscos, marcos, AC | A–O |
| T06 | Divisão de execução reconstruída | regressão pertinente F01–F07/backend/Node/Chrome | verification.json |
| T07 | Divisão de execução reconstruída | auditoria diff, gates, migrations e Git | relatório final; verification.json |
| T08 | Divisão de execução reconstruída | handoff para revisão independente | relatório final; revisão pendente |

Esta tabela não substitui o backlog original ausente nem demonstra sua numeração.

## D. F01–F07: estado técnico e dependências

| Frente | Estado informado / preservação verificável | Dependência residual |
|---|---|---|
| F01 | Aprovação técnica informada; contribuição limitada, primeira USER, fallback formal e isolamento preservados | proteção por pessoa ausente |
| F02–F03 | Aprovação técnica informada; mecanismo, supressão, estados N1 e budget preservados | originais completos das tasks não localizados; não se inventa distribuição |
| F04 | P2, H/F/T, W=7, L1=60, composição racional e intervalos protegidos | perfil de produção/autorizações não instalados |
| F05 | gramática G, censo completo/zero divergências, cinco categorias, DomainPolicy, retenção e preparação | certificação humana, utilidade, domínios e instituição pendentes |
| F06 | UUIDv4 público Chat/Widget/v2; BK-017 sem Message locator; Feedback exato | IDs secundários e limites por Conversation; migração geral não executada |
| F07 | v1 retirada no código (`bb50979`); preparo mensal, cleanup, ledger, protocolo v2, R-01/R-02/RV1 | ingresso real, autoridade externa, scheduler, backup, alertas e implantação |

A revisão F08 valida regressões do código atual; não reemite aprovações humanas
nem substitui os relatórios históricos versionados.

## E. Três E2E integrados

`backend/tests/test_f08_acceptance.py` usa PostgreSQL 18.6/pgvector 0.8.7 real,
fixtures com dois tenants e ledger real. Não instala o harness histórico v4.

**E2E-1:** admins/membros, sessão anônima Widget, credencial e troca de sessão
BK-016 v2 legítimas. Criação via API e turnos Chat/Widget/v2 usam autorização,
ownership, persistência, busca pgvector, RAG e fallback reais. Somente embeddings
e geração de IA são substituídos; clientes reais OpenAI são proibidos.
UTC controlado: primeira USER em 31/10/2026 23:59; evento exatamente em +7 dias
não altera a contribuição. Erro técnico persiste USER sem ASSISTANT. O cálculo
real produz H=[2,1,1], F=[1,2] para A e H=[2,1,0], F=[1,2] para B, antes da DP.
Esses números são dados sintéticos privados de teste, nunca payload público.

São publicadas as seis famílias H/F do trimestre por tenant (incluindo meses
vazios legítimos). O contrato público é mensal H/trimestral F. Há duas variantes:
RNG real para todas as células; e seleção H explicitamente controlada em teste
para alcançar a apresentação do intervalo F, preservando o RNG real de F. A
segunda não é evidência de utilidade estatística nem muda o algoritmo runtime.
Comparam-se snapshots/releases/charges e bytes base/journal/posição antes/depois
de repetição e Feedback; sem redraw, cobrança ou atualização. Base fixa uma vez
antes da publicação; 12 releases/snapshots e 25 linhas de journal/posição.

**E2E-2:** writer/reserva/CLI/lote com perfil legado, flags e aprovações de código
apenas monkeypatched em fixture não publicam v4. O guard inferior também não
consome intent v4. Fixtures históricas de snapshots protegidos com releases
medidas são lidas por GET/HEAD sem SQL de escrita. Base histórica é provisionada
uma vez, antes das tentativas; histórico incompatível impede H/F v5. Snapshot,
release, budget e evidência externa permanecem iguais. Node e Chrome observam o
consumo v5 real do painel, sem fallback v4.

**E2E-3:** Conversations/Messages, classificações por gramática real e marcas
positivas de teste existem. Uma DomainPolicy local **não registrada e não
aprovada** serve apenas ao cálculo puro; não se cria domínio de produção nem se
simula certificação humana. Contribuição T positiva (L1=60) não autoriza o writer.
H/F são publicados só no laboratório. DOMAIN_POLICIES permanece vazio, gates de
certificação fechados, T sem release/custo/intent/categorias públicas. O contrato
atual retorna `withheld_by_policy`; o renderer também cobre
`classification_unavailable` e os demais estados reais.

Resultados numéricos e comandos finais: [evidências](bk-019-f08-verification.json).
Um E2E verde não certifica classificação temática ou resistência operacional a
restore em infraestrutura inexistente.

## F. Garantias implementadas e limites da evidência

Asserções verificam dados persistidos, bytes externos, chamadas do sampler,
composição racional, status, payload e SQL somente leitura. A×B inclui escopo de
API, canais, fontes pgvector, ownership e Feedback. Históricos matemáticos de v4
permanecem exercitados por `tests/historical_v4.py`: algoritmo congelado no HEAD
inicial, substituição limitada a uma allowlist de suítes antigas em conftest e
banco `test_*`. O módulo também recusa importação fora de pytest/config.settings.test/banco test_; não é caminho runtime. Quatro casos históricos F07 usam esse
harness; E2E F08 e os casos v5 R-01/R-02/RV1 usam writers reais.

Os dois pontos de retirada são necessários: writer de snapshot e writer inferior
de reserva. Não há defesa dependente de frontend/settings/scheduler ausente.
Escritas ORM arbitrárias por proprietário do schema continuam fora da confiança
da aplicação, como nas F01–F07; F08 não promete impedir um DBA de alterar código.

## G. Privacidade formal

Adjacência add/remove de uma Conversation completa e registros derivados
elegíveis. Uma pessoa pode gerar k Conversations; a proteção de grupo degrada
com k. Login, IP, sessões e limites Widget não fazem person-level bounding.
H: histograma mensal de intensidade, uma célula por Conversation. F: histograma
de Conversations respondidas com/sem fallback em W; leitura trimestral compõe
três meses compatíveis, com seleção por H independente. T: cinco categorias,
contribuição normalizada L1=60; writer continua dependente de todas as condições
humanas/operacionais da F05. P2/q racional e ceiling H×F×T não mudam.
Supressão e estados são seguros; ausência/retido/bloqueado não vira zero. Intervalos
não expõem valores brutos nem asseguram precisão máxima individual. Snapshots
são imutáveis; repetição não implica sorteio novo. GET/HEAD não publicam.

## H. Exceções e comunicação

Feedback: ratings, comentários, timestamps, contagens e taxas exatos, segundo
permissões/filtros/ownership existentes; fora da DP H/F/T. Analytics não inclui
comentários; BK-017 administrativo autorizado os preserva. `last_login` segue
visível à administração conforme contrato atual. IDs secundários sequenciais
continuam no escopo aprovado F06; não houve migração geral. Painel/OpenAPI dizem
Conversation, não pessoa, e não prometem anonimato universal ou DP da plataforma.

## I. Certificação temática

F05 técnica não equivale a revisão independente humana, censo semântico humano,
validação de utilidade, autorização de domínio, aprovação institucional ou produção.
Preservam-se G/censo/zero divergências/cinco categorias/subconjuntos/retenção/
preparação e exigências de atestação. Digest, commit, teste verde ou booleano não
substituem autoridades humanas. DOMAIN_POLICIES=() e gates reais continuam fechados.

## J. Operação e autoridade externa

Nenhum ambiente de produção existe. O launcher F07 usa container PostgreSQL
exclusivo e nomes descartáveis. A autoridade dos testes usa base fixa inicial,
journal e posição separada, verificadores reais e locks PostgreSQL. Não é derivada
novamente do banco após perda/restore para autorizar o próprio estado. Os arquivos
são simulados, mutáveis, no laboratório; não são armazenamento confiável real.
R-01/R-02/RV1 continuam exigindo continuidade independente, sincronização e
quarentena conservadora. Nenhum clear/bypass foi introduzido.

Scheduler de preparo/retenção, staging, roles, backups, restore, monitoramento,
alertas, armazenamento independente resistente a rollback e responsáveis não
foram instalados/certificados. O runbook F07 descreve execução futura. Cleanup
permanece separado da publicação. Não há nova publicação real de H/F/T/v4.

## K. Registro consolidado de riscos

Todos os responsáveis e autoridades de aceite abaixo são **A DEFINIR**; o
proprietário que aprovou D-N1(a) não é presumido como aceitante desses riscos.
Não há prazo civil aprovado; a etapa aplicável é indicada individualmente.

| ID / severidade | Descrição e cenário | Impacto | Mitigação existente | Status | Evidência | Dependência pendente | Prazo/etapa | Responsável | Autoridade de aceite |
|---|---|---|---|---|---|---|---|---|---|
| R-01 / MEDIUM | Pessoa gera múltiplas Conversations; sem person-level bounding | inferência por pessoa maior que a garantia de uma Conversation | limites por Conversation; comunicação k/group privacy | HUMAN APPROVAL PENDING | painel/OpenAPI; F06 privacy boundaries; G | avaliação e aceite formal de risco por pessoa | antes do Marco 2 | A DEFINIR | A DEFINIR |
| R-02 / MEDIUM | Feedback exato revela ratings/comentários/horários | inferência adicional/correlação de participação | escopo institucional e ownership; sem Message locator no BK-017 | HUMAN APPROVAL PENDING | E2E-1; test_feedback; H | política institucional e aceite das exceções | antes do Marco 2 | A DEFINIR | A DEFINIR |
| R-03 / LOW | last_login exibido a admin autorizado | inferência sobre acesso de pessoa | RBAC/isolamento; documentação explícita | HUMAN APPROVAL PENDING | test_institution_users_api; H | aceite formal de visibilidade | antes do Marco 2 | A DEFINIR | A DEFINIR |
| R-04 / LOW | IDs secundários sequenciais permanecem em APIs autorizadas | inferência proporcional sobre entidades secundárias | UUIDv4 nos IDs sensíveis Conversation/Message; escopo F06 mantido | HUMAN APPROVAL PENDING | test_f06_public_identifiers; relatório F06 | avaliação proporcional/aceite do escopo residual | antes do Marco 2 | A DEFINIR | A DEFINIR |
| R-05 / MEDIUM | Preparação F05 confundida com certificação humana | divulgação temática sem legitimidade/qualidade demonstrada | gates em camadas; DOMAIN_POLICIES vazio; evidência humana separada | HUMAN APPROVAL PENDING | E2E-3; suites F05; I | revisão independente humana, utilidade, domínios, aprovação institucional | antes de T/Marco 2 | A DEFINIR | A DEFINIR |
| R-06 / MEDIUM | R-02 do protocolo F07: evidência externa ambígua não reconciliável automaticamente | instituição pode ficar em quarentena duradoura/indisponibilidade legítima | fail closed; sem refund/redraw/clear; R-01 e RV1 | EXTERNAL DEPENDENCY | test_f07_remediation/test_f07_rv1; relatório R-01/R-02 | decisão humana futura específica de reconciliação; nenhum bypass F08 | em incidente e antes do Marco 2 | A DEFINIR | A DEFINIR |
| R-07 / MEDIUM | Produção, scheduler, backup/restore, armazenamento externo e alertas ausentes | não há evidência de disponibilidade ou continuidade operacional | gates fechados; runbooks; laboratório PostgreSQL real | EXTERNAL DEPENDENCY | F07 runbook; verificação F08 | staging representativo e infraestrutura comprovada | Marco 2 | A DEFINIR | A DEFINIR |
| R-08 / MEDIUM | Histórico v4 incompatível impede publicação v5 | indisponibilidade conservadora; composição retroativa desconhecida | barreira existente preservada; v4 somente leitura | EXTERNAL DEPENDENCY | E2E-2; test_cohort_legacy_state/accounting | decisão operacional específica, sem reset/migração fictícia | antes de habilitar tenant com histórico | A DEFINIR | A DEFINIR |
| R-09 / LOW | Backlog original e pré-análise integral ausentes | rastreabilidade dos critérios originais incompleta | briefing identificado como fonte; T reconstruídas explicitamente | NOT VERIFIED | reconciliação F08; relatórios históricos | obter/confrontar originais, se recuperáveis | revisão independente | A DEFINIR | A DEFINIR |

Os R-01/R-02 desta tabela são riscos de privacidade residual; nomes homônimos de
findings do protocolo F07 mantêm o significado nos relatórios históricos. R-06
faz essa correspondência explicitamente. Nenhum risco foi aceito por documentação.

## L. Aprovações futuras

Revisão independente F08 pelo Claude Code; confirmação de fontes originais quando
recuperáveis; aceite formal dos riscos; certificação e utilidade F05; aprovação de
domínios/instituição; perfil de produção; responsáveis; infraestrutura e gates.
Nenhuma delas é deduzida de D-N1(a), digest, commit ou testes.

## M. Marco 1 — preparação para encerramento técnico

Checklist de implementação a confirmar pelas evidências finais e pela revisão:

- [x] D-N1(a), v5 canônica e painel v5; v4 histórica sem escrita.
- [x] E2E-1/2/3 implementados e aprovados em ensaio PostgreSQL.
- [x] Isolamento, Feedback exato, idempotência e T fechado cobertos.
- [x] Findings documentais/contrato/painel/governança tratados.
- [x] README, F06/D10, OpenAPI e riscos consolidados.
- [x] Regressão completa pertinente (2.936 backend; 1 Redis deselected não executado), 224 Node, 59 Chrome e auditoria final aprovadas.
- [ ] **Revisão independente F08 aprovada — HUMAN APPROVAL PENDING.**

O Codex prepara os critérios técnicos; não formaliza `BK-019 — TECHNICALLY COMPLETE`
como se já houvesse aprovação independente.

## N. Marco 2 — autorização operacional (bloqueado)

- [ ] Staging representativo e infraestrutura de produção.
- [ ] PostgreSQL compatível, roles e locks de sessão comprovados.
- [ ] Autoridade externa independente e armazenamento resistente a rollback.
- [ ] Scheduler de preparo e retenção; rotinas monitoradas.
- [ ] Alertas, backups, restore ensaiado e reconciliação operacional do ledger.
- [ ] Cutover D10 verificado no ingresso real.
- [ ] Certificação humana F05, utilidade, domínios e instituição aprovados.
- [ ] Aceite formal de todos os riscos e responsáveis operacionais definidos.
- [ ] Perfil de produção aprovado e autorização expressa para os gates.

Nenhum item pode ser substituído por ensaio laboratorial. Não se declara
`ANALYTICS — OPERATIONALLY AUTHORIZED`.

## O. Evidências e reprodução

Os comandos usam `venv/Scripts/python.exe backend/tests/f07_verify.py`, PostgreSQL
real e configurações de teste. Logs/JUnit ficam em `.pytest_cache/f08`; metadados,
contagens, falhas exploratórias e hashes ficam em
[bk-019-f08-verification.json](bk-019-f08-verification.json).
O [relatório final](bk-019-f08-implementation-report.md) registra os 27 itens do
handoff, arquivos e limitações. Skips/deselections/integração Redis são separados;
um teste excluído não é contabilizado como executado. Nenhum commit/staging/push.

## Matriz AC-F08 do briefing vinculante

Resultado final: 2.936 backend, 18 focados F08, 224 Node e 59 Chrome aprovados. A única integração Redis opt-in foi deselected e não executada. Verificações são referenciadas no JSON; a revisão independente
é pendência explícita e não é marcada VERIFIED pela existência desta documentação.

| AC | Implementação / arquivo ou serviço | Teste / evidência | Resultado | Status | Pendência |
|---|---|---|---|---|---|
| AC-F08-01 | D-N1(a), B, README, writers/OpenAPI | E2E-2; schema; diff | contrato implementado e registrado em arquivo; ainda sem commit por instrução | IMPLEMENTED | versionamento por commit futuro é responsabilidade posterior, não realizado |
| AC-F08-02 | Chat/Widget/v2 → persistência → coorte → publish_family → API | E2E-1, duas variantes | cadeia real ensaiada | VERIFIED | autoridade externa do laboratório não é produção |
| AC-F08-03 | escopo A×B em canais, RAG, coorte/API | E2E-1/3; isolamento F06 | tenants separados | VERIFIED | operação futura |
| AC-F08-04 | Feedback exato/card separado/RBAC | E2E-1; Feedback; Node/Chrome | exatidão, filtros e permissões preservados | VERIFIED | aceite residual R-02 |
| AC-F08-05 | publish_family/ledger/protocolo real | E2E-1 estado persistido + bytes + contador RNG | repetição sem redraw/custo duplicado | VERIFIED | nenhuma no escopo técnico |
| AC-F08-06 | panel/api.js e renderer existente | Node contrato; Chrome rede real | endpoint v5; sem fallback | VERIFIED | nenhuma no escopo técnico |
| AC-F08-07 | cohort-render.js e painel | Node todos estados; Chrome | ausente/bloqueado não é zero; falhas limpam valores | VERIFIED | nenhuma no escopo técnico |
| AC-F08-08 | monthly.publish_month/reserve_release retirados; leitor preservado | E2E-2 direto/CLI/lote/GET/HEAD | escrita recusada, histórico legível | VERIFIED | gates/compatibilidade de leitura existentes continuam aplicáveis |
| AC-F08-09 | bloqueio incondicional de ambos writers v4 | E2E-2 perfil legado + gates v5 em fixture | gates não reativam v4 | VERIFIED | nenhuma no escopo técnico |
| AC-F08-10 | releases/snapshots/charges e barreira histórica | E2E-2; cohort legacy/accounting | bytes e registros preservados; v5 incompatível bloqueada | VERIFIED | R-08 requer decisão específica futura |
| AC-F08-11 | authorized(T)/DomainPolicy/F05 | E2E-3; F05 regressão | sem T/custo/categorias, sem certificação fabricada | VERIFIED | certificação humana continua pendente |
| AC-F08-12 | painel/template/OpenAPI, G/H | Node/Chrome/schema; F06 | Conversation e exclusões explícitas | VERIFIED | person-level bounding ausente/R-01 |
| AC-F08-13 | notas F06 e referência bb50979 | diff; retired namespace F07 | cronologia preservada; retirada no código distinguida do ingresso | IMPLEMENTED | ingresso real: EXTERNAL DEPENDENCY |
| AC-F08-14 | README/OpenAPI/docs arquitetura | schema validado, checks e revisão do diff | contrato canônico e histórico coerentes | VERIFIED | nenhuma no escopo técnico |
| AC-F08-15 | K/L: R-01–R-09 com campos completos | inspeção do registro e diff | documentado sem aceite humano presumido | IMPLEMENTED | autoridades/responsáveis e aceite: HUMAN APPROVAL PENDING |
| AC-F08-16 | M/N independentes | inspeção documental e gates | Marco 1 não antecipa Marco 2 | IMPLEMENTED | revisão independente/autorizações futuras |
| AC-F08-17 | testes e checks pertinentes | verification.json; JUnit/logs | 2.936 backend + 18 focados F08 + 224 Node + 59 Chrome aprovados; checks exit 0 | VERIFIED | Redis opt-in deselected não executado; revisão independente pendente |
| AC-F08-18 | nenhuma migration ou matemática nova | diff + makemigrations + regressão | proteção e protocolos preservados | VERIFIED | nenhuma no escopo técnico |
| AC-F08-19 | settings/perfis/gates intactos | test_default_gates; auditoria final | só fixtures publicam; sem ativação real | VERIFIED | Marco 2 bloqueado |
| AC-F08-20 | relatório de 27 itens e evidências | implementação entregue para revisão | handoff preparado | IMPLEMENTED | aprovação independente: HUMAN APPROVAL PENDING |
