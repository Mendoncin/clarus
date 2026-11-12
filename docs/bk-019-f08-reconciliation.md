# F08 — reconciliação anterior às mudanças

Fonte vinculante: briefing F08 do proprietário do produto nesta sessão (D-N1(a)
aprovada). Não foi localizado no repositório o backlog original BK-019, os critérios
oficiais integrais F08, a pré-análise integral do Claude nem sua aprovação
independente final. O veredito A é informação do briefing, não um relatório
independente acessível. `rg --files` e busca textual em README/docs/.claude não
revelaram esses documentos. Não há AGENTS.md aplicável nos ancestrais ou na árvore.
Os relatórios F01, v4, F04–F07 e remediações versionadas são evidências históricas;
a aprovação técnica F01–F07 é informada pelo briefing e não é reemitida por F08.

Baseline: branch `feat/bk-019-product-analytcs`, HEAD
`bfe9009349ce3dd815c8006e7db37f8e15c08ff7`, árvore e index limpos,
54 commits à frente de main, sem upstream configurado. `activation.js` intacto.

| Superfície | Estado observado | Lacuna | Correção mínima |
|---|---|---|---|
| Painel/API | api.js consulta /api/institution/analytics/ (v4) | D-N1(a) | consultar /analytics/cohorts/, sem fallback |
| Renderer | render.js já delega v5 ao cohort-render.js | seletor depende de available_months v4; Feedback v5 não mostra taxas | reutilizar renderer, calendário público e taxas exatas separadas |
| v4 writer | monthly.publish_month cria snapshot e usa guard F07 | publicação possível com aprovações | retirada incondicional do writer |
| v4 ledger | privacy_accounting.reserve_release cria release | chamada interna direta ainda reserva orçamento | retirada incondicional da reserva v4, mantendo validador/leitor |
| CLI | analytics_monthly chama writer em lote após cleanup | task antiga poderia publicar | manter cleanup e chamar writer retirado; informar retirada |
| Outros callers | nenhum writer runtime alternativo de snapshots; guard usa reserve_release | entrada inferior de reserva | teste direto e teste do guard; sem alterar protocolo |
| v5 | publish_family/report, perfil P2, gates False/profil None | E2E multicanal ausente | usar serviços reais e fixtures isoladas |
| Histórico v4 | monthly_report valida snapshot/release; gates de leitura existentes | não pode apagar/recontabilizar | manter funções leitoras e testes de snapshots históricos |
| Composição | cohort_accounting.has_incompatible_v1_history bloqueia v5 | nenhuma | preservar e testar |
| Testes antigos | publicam v4 para testar ruído, ledger, concorrência e retenção | deixarão de exercitar propriedades com writer retirado | arquivar implementação histórica exclusivamente em tests, harness explícito e banco test_ |
| Autoridade F07 | f07_evidence_fixtures.provision fixa base uma vez, journal/posição separados | nenhum ensaio equivale a autoridade de produção | reutilizar protocolo real; nunca repinar após perda/restore |
| T/F05 | DOMAIN_POLICIES=(), gates e certificação separados | E2E sem certificação | dados temáticos de teste sem criar autorização |
| Documentos | README desatualizado; F06 contém estado anterior à retirada F07 | F-01/F-04 | notas de supersessão, OpenAPI e governança |

## Tasks e autoridade

A nomenclatura T01–T08 é reconstruída, sem equivalência comprovada com backlog
oficial ausente. T01 (D-N1), T02 (E2E), T03 (writer e painel), T04 (documentos),
T05 (governança) são explicitamente requeridas pelo briefing. T06 (regressão),
T07 (auditoria técnica/gates), T08 (handoff à revisão independente) são uma divisão
de execução da F08, não texto original nem novas decisões de produto.

PostgreSQL descartável será acessado pelo launcher F07; container dedicado
`clarus-bk012-postgres` estava parado e foi iniciado. Banco separado
`clarus_f07_f08`/`test_clarus_f07_f08`; o launcher obtém credenciais do container e sobrepõe DB_* e OPENAI_API_KEY; o carregamento preexistente de settings base ainda chama load_dotenv, sem expor segredos nos resultados.
OpenAI é proibida pelas fixtures existentes. Não existe produção.

## Fontes efetivamente acessíveis

| Fonte | Disponibilidade e uso |
|---|---|
| Backlog original BK-019 / critérios oficiais integrais F08 | Não localizados; não reconstruídos como originais |
| Briefing vinculante F08 desta sessão | Disponível; autoridade de D-N1(a), AC-F08-01–20 e escopo executado |
| Pré-análise integral Claude F08 | Não localizada; veredito A e ausência de CRITICAL/HIGH são informações do briefing |
| Revisão independente final F08 | Ainda pendente; nenhum resultado/aceite inventado |
| F01, implementação v4 e F04/closure/R1/R2/N1/N2 | Relatórios versionados disponíveis; F03 autônomo não encontrado (limitação já anotada em F04) |
| F05 implementation/structural/evaluation/remediações | Disponíveis; evidência técnica não equivale a certificação humana independente |
| F06 implementation/D10 assessment/verification/runbook | Disponíveis e históricos; supersessão F07 necessária |
| F07 implementation/decisions/R-01/R-02/RV1/runbook/verification | Disponíveis; decisions já distingue reconstrução e ausência de fonte integral |
| Aprovações humanas/operacionais reais e domínio de produção F05 | Não localizadas; registry vazio e gates fechados não substituem essas aprovações |

Busca complementar incluiu arquivos ocultos em `.claude` (diretório vazio), nomes
de backlog/pré-análise/F08 e conteúdo por D-N1(a), AC-F08 e veredito. As novas
referências F08 não são tratadas como descoberta de uma fonte original.
