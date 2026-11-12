# BK-019 v4 — R1/R2: mecanismo numérico privado experimental

**Atualização N1 — disponibilidade temática:** este relatório mantém a prova e
a evidência histórica do mecanismo numérico R1/R2. A decisão de disponibilidade
por falha individual era um canal fora dessa proteção; a [remediação N1](bk-019-n1-coverage-remediation.md) separa cobertura operacional independente
e classificações válidas. Clipping, ruído, fingerprint do perfil numérico,
reporting_version, composição e consumo do ledger não mudam. A política estática
`:kg-op1` mascara uniformemente detalhes temáticos de releases antigos sem
reamostrar nem reembolsar orçamento; atividade/fallback numericamente compatíveis
continuam sujeitos aos gates existentes. Não se desfazem inferências anteriores.
Feedback, D10 e os limites por Conversation/mês permanecem fora de uma alegação
de privacidade de ponta a ponta. Publicação continua desabilitada.


**REMEDIATION COMPLETE WITH LIMITATIONS — RELEASE DISABLED.**
Implementação para revisão independente; não é autorização de divulgação.
`CLARUS_ANALYTICS_ACTIVITY_ENABLED=False`, `CLARUS_ANALYTICS_THEMES_ENABLED=False`,
ambas as aprovações gerais e ambas as aprovações específicas do classificador
continuam False. O registro de domínios de produção continua vazio.
`CLARUS_ANALYTICS_PRIVACY_PROFILE=None`: não existem parâmetros vinculantes de
produção. Nenhuma chave foi criada/populada e nenhuma infraestrutura foi instalada.

## Inspeção e escopo

Estado inicial: branch `feat/bk-019-product-analytcs`, HEAD
`f89ceeb63f82e17b8e53838e5bbce49571151fdd`, árvore limpa. F2/F3 já estavam
incorporados nesse HEAD e permanecem preservados. Não se criaram commits.

Não foi encontrado um relatório R1/R2 separado no repositório. Foram examinados
os achados fornecidos na solicitação, a decisão de divulgação, o relatório v4,
os testes adversariais existentes e o inventário D10. Os percentuais 52%/57%
fornecidos são evidência da análise anterior, não novas medições desta entrega.

R1: `count < 30`, `denominator < 100` e `count >= 10` consultavam valores brutos.
R2: um HMAC escolhia um deslocamento em suporte finito. Mover esse deslocamento
não oculta as fronteiras; pisos brutos preservavam transições determinísticas.
Também faltavam clipping consistente e contabilização entre versões/publicações.
A implementação antiga foi removida, não mantida como fallback.

## Unidade, vizinhança e limites da afirmação

A unidade é a **contribuição limitada de uma Conversation a um mês UTC**, na
instituição à qual pertence. Considere o banco lógico de bundles mensais, cada
um contendo um indicador de início, Messages selecionadas e no máximo uma
categoria. Vizinhos diferem pela adição/remoção de UM bundle completo; todos os
outros bundles e os parâmetros públicos permanecem iguais. Não é adjacência por
adição de uma Message arbitrária a um bundle existente. Substituir/editar um
bundle inteiro pode ser tratado conservadoramente como remoção + adição,
com limite `2ε`. Não há restrição sobre o tamanho bruto do bundle antes do clipping.

O indicador de início é derivado da primeira USER em toda a história da
Conversation, não de `Conversation.created_at`. Remover uma Conversation de
toda a história pode afetar vários meses; remover seu primeiro USER também pode
mudar o mês de início. As liberações desses meses compõem sequencialmente.
Não se alega composição paralela entre meses. A contabilidade abaixo cobra todos
os meses, mesmo os que uma Conversation específica não afetou.

Uma pessoa pode criar muitas Conversations, inclusive Widget anônimo. Não há
limite verificável de Conversations por pessoa. **Não é privacidade diferencial
por usuário/pessoa, anonimização ou garantia para toda a plataforma.**

A afirmação matemática aplica-se SOMENTE ao mecanismo de estatísticas numéricas
limitadas e ao pós-processamento dessas estatísticas. Ficam fixos a configuração,
as autorizações, domínios aprovados, estado de cobertura/retenção e calendário de
liberação. Falhas/estados operacionais, `not_classified`, timestamps de publicação,
latência/consumo de recursos, Feedback, IDs e publicações legadas ficam fora dessa
afirmação. Em particular, cobertura pode falhar por eventos relacionados a uma
Conversation; não se afirma DP do estado operacional de cobertura nem da resposta
HTTP completa. Essas exclusões impedem uma alegação de privacidade de ponta a ponta.

## Clipping e snapshot consistente dos inputs

`analytics_contributions.bounded_inputs()` executa UMA instrução SQL PostgreSQL,
com subqueries correlacionadas e `ARRAY(SELECT ... LIMIT C_MESSAGES)` por
Conversation. Um cursor em lotes continua lendo o mesmo snapshot MVCC dessa
instrução. Não são selecionados textos de Messages, perguntas ou identidades:
somente papéis, booleanos da regra formal de fallback, primeira data USER e um
código fixo de categoria. A regra de fallback e o classificador não foram alterados.

| Estatística | Seleção determinística por Conversation/mês | Sensibilidade add/remove |
|---|---|---:|
| Conversations iniciadas | primeira USER histórica pertence ao mês | 1 |
| Messages | primeiras `C_MESSAGES`, por `(created_at, pk)` | `C_MESSAGES` |
| ASSISTANT | primeiras `C_ASSISTANT` ASSISTANT dentro das Messages selecionadas | `C_ASSISTANT` |
| fallback | subconjunto dessas ASSISTANT que satisfaz a regra formal existente | `C_ASSISTANT` |
| histograma temático | primeiro código elegível por `(category, pk)`, no domínio fixo aprovado | norma L1 ≤ 1 |

`0 <= fallback <= assistant <= C_ASSISTANT <= C_MESSAGES`. Não há dependência
de ordem implícita de consulta. `unknown`, versões antigas e domínios sem
aprovação são excluídos; os cinco bins aprovados, inclusive os de contagem zero,
passam pelo mecanismo. O pós-processamento mascara categorias não aprovadas
na lista pública dos domínios, mesmo se o ruído as tornaria recorrentes. Uma
Conversation não pode incrementar vários bins.

Captura, publicação e limpeza mantêm a trava da Institution. USER é persistida
antes da chamada ao provedor; ASSISTANT/captura são persistidas posteriormente.
Um snapshot pode legitimamente conter USER sem ASSISTANT ainda confirmada.
A instrução única impede combinar inputs numéricos obtidos antes/depois de um
commit, inclusive se algum writer não tomar a trava institucional. Teste PostgreSQL
confirma um commit de Message + marca após a declaração do cursor e antes do
consumo de linhas: todos os inputs permanecem no snapshot anterior.

Com atividade bloqueada e apenas temas autorizados, a consulta de contribuição
não seleciona Messages. Com temas bloqueados não consulta KnowledgeGapMark.
Meses vencidos continuam `not_classified` e não recuperam marcas (F2).

## Distribuição e amostragem exatas

Cada métrica configura uma razão racional `q=a/b`, `0<a<b`. Esse é o parâmetro
exato da distribuição, não uma aproximação de `exp(-ε/s)` em ponto flutuante.

Amostram-se `G1,G2` independentes com
`P(G=k)=(1-q)q^k`, `k=0,1,...`, e usa-se `Z=G1-G2`.
Cada incremento geométrico é um Bernoulli exato:
`secrets.randbelow(b) < a`. Não há `random`, floats, truncamento, limite de
repetições, seed persistido, HMAC ou offset limitado no caminho de produção.
A função aceita `randbelow` como argumento Python explícito para testes; não
existe configuração/entrada HTTP para trocar a fonte de aleatoriedade.

Para qualquer inteiro `z`, somando a série geométrica:

```text
P(Z=z) = sum[j>=0] (1-q)^2 q^(2j+|z|)
       = (1-q)^2 q^|z| / (1-q^2)
       = (1-q)/(1+q) q^|z| > 0.

sum[z in Z] P(Z=z)
 = (1-q)/(1+q) [1 + 2q/(1-q)] = 1.
```

A distribuição tem suporte em TODOS os inteiros. A amostragem termina quase
certamente, com número esperado de incrementos `2q/(1-q)`. Recursos finitos e
temporização não são incluídos na afirmação matemática. O modelo ideal pressupõe
bits independentes uniformes; a implementação usa a fonte criptográfica do SO.
A qualidade dessa fonte e a adequação operacional exigem revisão independente.

## Derivação da garantia numérica e composição

Se `|f(D)-f(D')| <= s`, para qualquer saída inteira `y`:

```text
P[f(D)+Z=y] / P[f(D')+Z=y]
 = q^( |y-f(D)| - |y-f(D')| )
 <= q^(-s) = exp(s ln(1/q)).
```

A desigualdade triangular limita o expoente em `[-s,s]` para TODOS os inteiros,
não apenas uma amostra de saídas. A razão reversa tem o mesmo limite. Somar
sobre qualquer evento preserva a desigualdade. Logo o mecanismo ideal é
`(ε,0)`-DP, com `ε=s ln(1/q)`, sob a vizinhança e exclusões definidas acima.

Para o histograma com o mesmo `q_topics` nos cinco bins, a razão conjunta é
limitada por `q_topics^(-||h(D)-h(D')||1) <= 1/q_topics`. Não se cobra cinco vezes
essa parcela: a prova usa o limite L1 do vetor, não uma suposição de independência
dos dados. Uma edição que troca uma categoria por outra é substituição de bundle,
não a vizinhança add/remove original.

```text
ε_release = ln(1/q_conversations)
          + C_MESSAGES  ln(1/q_messages)
          + C_ASSISTANT ln(1/q_assistant)
          + C_ASSISTANT ln(1/q_fallback)
          + ln(1/q_topics).

R_release = exp(ε_release) = produto exato de (1/q_i)^s_i.
ε_history <= soma[releases atuais] ε_release;
R_history = produto[releases atuais] R_release.
```

As correlações entre numerador, denominador, Messages e Conversations não
permitem descontar orçamento. Cada amostra de ruído é independente; composição
sequencial protege a divulgação conjunta. Cobrar o perfil completo mesmo quando
alguma parte está retida é conservador. Reutilizar o mesmo snapshot não é nova
liberação e não consome orçamento adicional.

`PrivacyProfile` exige explicitamente versão de relatório, dois limites de
contribuição, `q` por métrica/vetor, `release_limit_ratio` e
`cumulative_limit_ratio`. São razões racionais que representam `exp(ε_max)`.
Validação e consumo comparam Fractions exatamente; logs aproximados são usados
somente no relatório de utilidade. Nenhum valor vinculante foi escolhido para
produção. O perfil de teste está isolado em `backend/tests/privacy_fixtures.py`.

Referências primárias de enquadramento: [Dwork e Roth, composição e
pós-processamento](https://www.cis.upenn.edu/~aaroth/Papers/privacybook.pdf);
[Canonne, Kamath e Steinke, riscos numéricos e mecanismos discretos](https://arxiv.org/abs/2004.00010).
A derivação específica acima é desta implementação e ainda requer revisão externa.
Testes de distribuição/amostragem não substituem a derivação.

## Pós-processamento e fallback

Faixas, `insufficient_data` e recorrência consultam EXCLUSIVAMENTE contagens
protegidas. Os limiares 30/100/10 são agora aplicados aos valores ruidosos; não
existe piso equivalente sobre os valores brutos. As seis faixas existentes foram
preservadas como representação experimental, não como intervalos garantidos do
volume bruto ou do volume sem clipping. Falsos positivos/supressões são possíveis.

Fallback amostra separadamente o numerador limitado e o denominador ASSISTANT
limitado; ambas as parcelas estão no orçamento. O pós-processamento retorna
`insufficient_data` se o denominador protegido é <100, se sua margem inferior
é não positiva, se o numerador protegido está fora de `[0,denominador]`, ou se a
incerteza protegida for excessiva. Não consulta novamente os inputs brutos.

Para cada ruído, o menor raio inteiro `r` satisfaz
`P(|Z|>r)=2q^(r+1)/(1+q) <= 1/40`, calculado exatamente. A união das duas caudas
tem probabilidade <=1/20. Isso é um critério de utilidade, NÃO um delta de DP.
Com os valores protegidos `n,d`, calcula-se a caixa de razões
`[max(0,(n-rn)/(d+rd)), min(1,(n+rn)/(d-rd))]`. Se sua largura exceder 5 pp,
a taxa fica indisponível. Senão, a razão protegida é convertida na faixa de
5 pp existente, com terminal `[95%,100%]`.

A faixa publicada contém a razão PROTEGIDA; não é intervalo de confiança de 95%
da taxa verdadeira. O limite de cauda é incondicional e não fornece cobertura
condicional após a seleção por utilidade. O mecanismo protege o quociente de
contribuições limitadas, que pode diferir da taxa de todas as respostas brutas.

## Snapshots, ledger e migration

A unicidade antiga `(institution, month, definitions_version)` impedia duplicar
uma definição, mas permitia outra liberação em uma definição nova. Política/key ID
apenas ocultavam um snapshot incompatível; isso não era uma contabilidade.

`institutions/0003_analytics_privacy_release` adiciona um único modelo:
`AnalyticsPrivacyRelease`, único por `(institution,month)`, independente do snapshot.
Guarda somente perfil público, digest, custo racional, marcador legado e timestamp.
Não guarda inputs privados, valores protegidos intermediários, ruído ou sementes.

Sob a mesma trava da Institution, a publicação reserva o mês e verifica o produto
dos custos de TODAS as liberações atuais da instituição contra o limite cumulativo.
O primeiro perfil fica congelado; trocar parâmetros/versão do perfil não reinicia
orçamento. Alterações futuras exigem migração/revisão explícita que preserve custos.
Esse congelamento também impede aumentar silenciosamente o limite cumulativo.

Reserva, validação, snapshot e prazo de primeira publicação (F2) estão na mesma
transação. Falha desfaz tudo; saída parcial não é autorizada. Revogação de gates
ou mudança de parâmetros durante a operação também provoca rollback. GETs,
reinicializações e tentativas concorrentes reutilizam o snapshot. Uma nova
versão, key ID, política ou exclusão de snapshot não autoriza outro draw para o
mesmo mês. Se o snapshot desapareceu, a resposta fica retida. Outro mês exige
orçamento e perfil compatíveis; por isso existe um limite real de horizonte.

A migration reserva meses de todos os snapshots legados e preserva integralmente
seus payloads. O custo legado é `unknown`, nunca zero nem parte de uma alegação
numérica de DP do histórico inteiro. Meses legados não podem ser reamostrados.
A reversão vazia é testada; com qualquer reserva, a reversão é bloqueada antes
de descartar a tabela. Não apagar o ledger nem usar `--fake` para reiniciar custos.
Rollbacks de código precisam preservar proteção e metadados.

## Feedback e D10: superfícies residuais sem alteração de contrato

| Superfície existente | Exposição confirmada | Relação com a garantia |
|---|---|---|
| `GET /api/institution/analytics/` | `quality.feedback`: totais/positivos/negativos exatos, taxas, estado atual por Feedback.created_at | mudanças de votos revelam atividade mensal fora do snapshot protegido |
| `GET /api/institution/summary/` | `feedback_30_days`: contagens exatas em janela móvel | diferenças entre consultas revelam eventos/timing fora do mecanismo |
| `GET /api/feedback/` e detalhe | `id`, `message` global, assistant, canal, rating, comentário, created_at, updated_at | referências/tempos individuais permitem ligação com outros endpoints |
| Chat (`ConversationSerializer`, `MessageSerializer`, turns) | IDs globais inteiros de Conversation/Message, datas e conteúdo autorizado próprio | saltos entre IDs próprios são um canal de atividade global |
| Widget (`WidgetMessageSerializer`) | IDs globais de Message em histórico/turns/rotas Feedback | sessões múltiplas não delimitam uma pessoa; lacunas de IDs continuam observáveis |
| Integration (`IntegrationConversationSerializer`, `IntegrationMessageSerializer`) | IDs globais Conversation/Message em listas/históricos/turns | ligação e inferência temporal mesmo sem acesso a registros estrangeiros |

BK-017, permissões, payloads e IDs não foram alterados. Feedback e IDs podem
funcionar como divulgação auxiliar determinística; não se pode promover a
privacidade do mecanismo numérico a privacidade da resposta HTTP/plataforma.
Os testes mantêm a comprovação de Feedback ao vivo e de `message` inteiro.

Alternativas mínimas para decisão explícita:

1. Separar a superfície de métricas privadas da superfície de Feedback autorizado,
   retirar Feedback exato de contratos que pretendam carregar uma garantia ou
   substituí-lo por outra liberação com orçamento. Isso altera contratos BK-017/
   resumo/painel e exige decisão própria; separar rotas sem revogar o acesso
   exato NÃO fecha o canal para o mesmo adversário.
2. Preservar Feedback exato com uma aceitação fundamentada que exclua claramente
   essa superfície e proíba alegações de proteção institucional de ponta a ponta.
3. Migrar IDs públicos para identificadores opacos aleatórios, com versão de API,
   backfill e migração dos clientes; [inventário D10](architecture/public-identifiers-proposal.md).
   Emitir IDs antigos e novos durante compatibilidade mantém o canal antigo.
4. Avaliar também datas/ordenação e observabilidade operacional na decisão de
   liberação. Faixas/noise novos não autorizam aceitar esses riscos tacitamente.

## Utilidade — experimento reprodutível, não calibração de produção

Comando: `python3 /tmp/clarus-run.py backend/tests/analytics_privacy_utility.py`.
Perfil exclusivamente sintético: C_MESSAGES=20, C_ASSISTANT=10;
q=(9/10,199/200,99/100,99/100,9/10). Custos ε aproximados por componente:
0,105361; 0,100251; 0,100503; 0,100503; 0,105361.
ε_release≈0,511979; teto mensal ilustrativo ln(2), cumulativo ln(1000)≈6,907755.
O perfil congelado permite no máximo 13 meses novos nesse cenário. Não são
valores aprovados/propostos como vinculantes para produção.

5.000 repetições por volume; cada Conversation contribui 10 USER + 10 ASSISTANT,
das quais 2 são fallback, e uma categoria por Conversation distribuída igualmente
no domínio. A fonte determinística está somente no script de teste, injetada no
sampler. Resultado final salvo no JSON complementar; seed do EXPERIMENTO é
pública e não configura qualquer publicação do app.

| Conversations/mês | Faixa de Conversations | Fallback indisponível | Ruído absoluto mediano Conversations / Messages / ASSISTANT / fallback | Categoria verdadeira recorrente | Categoria de contagem zero publicada |
|---:|---|---:|---|---:|---:|
| 20 | 81,12% insuficiente; 18,88% `30_99` | 100% | 7 / 135 / 67 / 70 | 27,66% (contagem 4) | 18,38% |
| 150 | 99,78% `100_249`; 0,22% `30_99` | 100% | 7 / 141 / 70 / 70 | 95,10% (contagem 30) | 17,86% |
| 2.000 | 100% `1000_4999` | 0% | 7 / 142 / 71 / 68,5 | 100% (contagem 400) | 18,32% |

Ruído mediano relativo de Conversations: 35%, 4,67%, 0,35%; de Messages:
33,75%, 4,70%, 0,355%. Percentis 95 absolutos ficaram aproximadamente em
28–29 Conversations, 597–608 Messages, 294–304 ASSISTANT e 298–308 fallbacks.
A faixa de Conversations de 20 tem falsos positivos em 18,88% das repetições.
A categoria com contagem 30 sofreu supressão em 4,90%; uma categoria vazia ainda
pode aparecer (~18%), conforme a cauda do ruído com esses parâmetros.

A taxa de 20% do cenário grande foi publicada com erro mediano de 2,5 pp no ponto
médio da faixa, também consequência do enquadramento em bandas. Ter 2.000
Conversations NÃO basta por si só: esse cenário tem denominador limitado 20.000.
Com poucas respostas por Conversation, a utilidade da taxa pode continuar ruim.
As faixas pequenas e a recorrência temática têm utilidade inadequada neste perfil.
Mudar ε, limiares, limites, horizonte ou representação é decisão de produto/revisão
independente; não se enfraqueceu a distribuição para deixar o painel atraente.

## Arquivos e validação

Runtime: `backend/apps/institutions/privacy.py`, `disclosure.py`,
`analytics_contributions.py`, `privacy_accounting.py`, `monthly.py`, `models.py`,
`backend/config/settings/base.py`.
Migration: `backend/apps/institutions/migrations/0003_analytics_privacy_release.py`.
Testes: `backend/tests/privacy_fixtures.py`, `analytics_privacy_utility.py`,
`test_analytics_privacy_mechanism.py`, `test_analytics_privacy.py`,
`test_analytics_privacy_concurrency.py`, `test_analytics_privacy_migrations.py`,
`test_analytics_v4.py`, `test_knowledge_gaps.py`, `test_knowledge_gap_retention.py`.
A expectativa F2 após exclusão foi fortalecida: além de não classificar marcas
vencidas, agora não se cria outra liberação para um mês consumido.

A prova matemática, cálculos exatos de PMF/caudas/likelihood e testes de sampler
são separados das simulações empíricas. A comparação AST confirmou classificador,
domínios, regra de fallback e módulo de retenção idênticos ao HEAD inicial.
Documentação atualizada: este relatório e o JSON de utilidade, README, decisão
de divulgação, contratos API/conversations, política temática, proposta D10 e
administração institucional. Não foram alterados endpoints Feedback ou IDs.

### Comandos e evidências

O runner `/tmp/clarus-run.py` reutiliza o PostgreSQL/pgvector 18 isolado existente
(`clarus-bk012-postgres`, porta 55432) e o venv Windows, sem imprimir credenciais.
Nenhuma alteração no PostgreSQL nativo ou em containers alheios. Testes usam
bancos descartáveis, com SDKs reais OpenAI proibidos; nenhuma chamada OpenAI.
A migration foi aplicada/revertida/testada em bancos de teste, não em produção.

| Comando executado | Resultado |
|---|---|
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_analytics_privacy* backend/tests/test_analytics_v4.py backend/tests/test_analytics_v4_concurrency.py backend/tests/test_knowledge_gaps.py backend/tests/test_knowledge_gap_retention.py backend/tests/test_knowledge_gap_retention_concurrency.py backend/tests/test_n2* backend/tests/test_institution*analytics*.py -q` | 495 passed, 52,49 s, antes dos cinco testes de reforço finais. |
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_analytics_privacy.py backend/tests/test_analytics_privacy_concurrency.py backend/tests/test_n2_publication_security.py -q` | 65 passed, 11,19 s, após máscara de domínio e rollback de gate individual. |
| `python3 /tmp/clarus-run.py -m pytest backend/tests/test_analytics_privacy_mechanism.py -q` | 31 passed, 0,97 s; PMF, normalização, caudas, likelihood, composição, sampler e configurações inválidas. |
| `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | 206 passed, 0 failed. |
| `python3 /tmp/clarus-run.py backend/tests/panel_browser_server.py`, seguido de `node.exe backend/tests/js/panel-browser-smoke.mjs` | Chrome real: 55 passed, 0 failed; banco/servidor temporários removidos no encerramento. |
| `python3 /tmp/clarus-run.py backend/manage.py check` | No issues (0 silenced). |
| `python3 /tmp/clarus-run.py backend/manage.py makemigrations --check --dry-run` | No changes detected. |
| `python3 /tmp/clarus-run.py backend/manage.py spectacular --validate --fail-on-warn --file backend/.r1-r2-schema-temp.yaml` | Exit 0, sem warnings; artefato temporário removido. |
| `python3 /tmp/clarus-run.py -m ruff check .` e `python3 /tmp/clarus-run.py -m ruff format --check .` | All checks passed; 238 arquivos formatados. |
| `git -c core.safecrlf=false diff --check` | Exit 0. |
| `python3 /tmp/clarus-run.py backend/tests/analytics_privacy_utility.py` | 15.000 repetições sintéticas, JSON de teste versionado ao lado deste relatório. |

A primeira suíte completa passou 1929 testes, 1 deselected, 282,49 s.
A execução FINAL `python3 /tmp/clarus-run.py -m pytest -q`, após os três
últimos testes e reforços de domínio/revogação individual de gate, passou
**1932 testes, 1 deselected, em 286,45 s (4min46s)**. O excluído é o teste Redis opt-in; não foi executado
nesta tarefa. Não há alegação de validação com SMTP externo/leitor de tela.

As primeiras rodadas encontraram expectativas antigas sobre denominador/republicação
e uma referência de perfil faltante durante a edição; foram corrigidas antes
das rodadas verdes. O teste que simula definitions_version futura usa a resposta
sem o helper legado que fixava 4, sem mudar o contrato atual da API.

Logs locais: `/tmp/clarus-r1-r2-regression.log`,
`/tmp/clarus-r1-r2-last-focused.log`, `/tmp/clarus-r1-r2-full-final.log`,
`/tmp/clarus-r1-r2-node.log`, `/tmp/clarus-r1-r2-browser.log`,
`/tmp/clarus-r1-r2-browser-server.log`, `/tmp/clarus-r1-r2-utility-final.json`.

## Decisões ainda pendentes

Aprovar parâmetros e utilidade aceitável; definir horizonte/orçamento cumulativo e
procedimento de transição sem reset; revisar independentemente prova, código e
suposições operacionais; decidir Feedback e D10; validar/aprovar classificador e
domínios; confirmar política/agendamento de retenção. Nada disso foi autorizado
por testes ou por esta implementação. **Activity e themes continuam desabilitados.**


## Inventário final e estado Git

Mesma branch `feat/bk-019-product-analytcs` e HEAD inicial
`f89ceeb63f82e17b8e53838e5bbce49571151fdd`. **14 arquivos rastreados
modificados + 12 novos = 26 arquivos**, todos sem staging/commit. Nenhuma branch
criada/trocada, push, PR, merge, amend, rebase ou reescrita de histórico.

- `README.md`
- `backend/apps/institutions/analytics_contributions.py`
- `backend/apps/institutions/disclosure.py`
- `backend/apps/institutions/migrations/0003_analytics_privacy_release.py`
- `backend/apps/institutions/models.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/institutions/privacy.py`
- `backend/apps/institutions/privacy_accounting.py`
- `backend/config/settings/base.py`
- `backend/tests/analytics_privacy_utility.py`
- `backend/tests/privacy_fixtures.py`
- `backend/tests/test_analytics_privacy.py`
- `backend/tests/test_analytics_privacy_concurrency.py`
- `backend/tests/test_analytics_privacy_mechanism.py`
- `backend/tests/test_analytics_privacy_migrations.py`
- `backend/tests/test_analytics_v4.py`
- `backend/tests/test_knowledge_gap_retention.py`
- `backend/tests/test_knowledge_gaps.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/api.md`
- `docs/architecture/conversations.md`
- `docs/architecture/knowledge-gap-categories-proposal.md`
- `docs/architecture/public-identifiers-proposal.md`
- `docs/bk-019-r1-r2-remediation.md`
- `docs/bk-019-r1-r2-utility-test-only.json`
- `docs/institutional-administration.md`

Veredito: **REMEDIATION COMPLETE WITH LIMITATIONS — RELEASE DISABLED**.
A implementação numérica tem definição/prova e verificação técnica; a revisão
independente, os parâmetros e as decisões de produto/Feedback/D10 continuam
pendentes. Não há autorização de produção ou alegação de plataforma privada.
