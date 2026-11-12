# BK-019-F04 — notas estatísticas e parâmetros técnicos

Estas notas descrevem a implementação técnica J1–J5; produção permanece bloqueada.
O artefato antigo `bk-019-f04-utility-test-only.json` registra o mecanismo anterior,
incluindo o contraexemplo da seleção por largura, e não é evidência do contrato atual.

## Unidade, janela e orçamento

Adjacência add/remove de uma Conversation completa e seus registros elegíveis.
Primeira mensagem USER persistida define t₀ e a coorte mensal UTC; não se usa
Conversation.created_at. A janela é `[t₀,t₀+7 dias decorridos)`, inclusive em
transições de mês/ano e offsets de horário. Consolidação: fechamento mensal UTC
+8 dias (W+1). Turnos posteriores são descartados destes estimandos; não se mede
todo o histórico de Messages ou o desempenho irrestrito do assistente.

P2 técnico, versão `P2-technical-v1`:

| Família | q racional exato | Sensibilidade L1 | exp(ε) exato |
|---|---|---|---|
| H | 7408182207/10000000000 | 1 | 10000000000/7408182207 |
| F | 8187307531/10000000000 | 1 | 10000000000/8187307531 |
| T | 9950124792/10000000000 = 1243765599/1250000000 | 60 | (1250000000/1243765599)^60 |

`exp(B_max) = (10000000000/7408182207) × (10000000000/8187307531) ×
(1250000000/1243765599)^60`, exatamente, sem folga. Assim
`B_max = ln(exp(B_max)) ≈ 0,8`; as parcelas informativas são aproximadamente
0,3, 0,2 e 0,3. Nenhum log/float autoriza consumo. `p2_profile()` constrói a
Fraction exata; testes verificam igualdade com H×F×T. H e F são vetores de
sensibilidade 1, não cobranças por célula. T é um vetor de sensibilidade 60.

A composição é sequencial dentro da mesma coorte e paralela entre coortes
disjuntas: `max_m B(m)`. Os testes anteriores de 24/60/120 meses permanecem,
com teste adicional do teto P2 sem folga. Ledger append-only, unicidade
família/coorte, exclusão de snapshot sem restituição ou redraw, interlocks
bidirecionais v1/v2 e bloqueio conservador de legado são preservados. Configuração
nova só inicia em trimestre UTC. O parser histórico aceita datas anteriormente
permitidas para não invalidar ou reescrever releases já consumidas; configuração
runtime usa a validação nova e trimestres mistos são bloqueados. Releases de uma
janela histórica diferente de W=7 são retidos pela política no contrato atual,
sem alteração da evidência persistida.

Pressupostos: primeira USER e seus metadados permanecem estáveis na persistência
ordinária, amostragem geométrica exata, independência dos sorteios, integridade do
ledger e ausência de alterações históricas privilegiadas. Uma pessoa pode criar
múltiplas Conversations. Não há garantia por pessoa, sessão Widget, Feedback
exato, IDs globais (D10), classificador ou produto inteiro. DBA/owner com poderes
de DDL permanece fora da garantia append-only da aplicação.

## H e T01

H contém exatamente uma contribuição em 1, 2–4 ou ≥5 USER dentro de W.
T01 soma suas três células protegidas, sem novo ruído. A distribuição exata é a
soma de três geométricas bilaterais, ou diferença de duas NB(3,q_H); o raio mínimo
com cauda ≤1/20 é 17 no P2. O intervalo é
`[max(0,H_protegido−17), max(0,H_protegido+17)]`, com cobertura incondicional
≥95%, inclusive após clipping não negativo. Em N=250 sua meia-largura de referência
é 17/250=6,8% (≤10%). Cobertura não é certeza por intervalo observado.

T01 sempre é emitida após H válido. `limited_utility` compara o raio com 10% do
total protegido; soma não positiva também recebe aviso. Isso é descrição da
utilidade, nunca gate de publicação. O painel não conclui tendência/desempenho.

Proporções H projetam células a não negativas e normalizam em 10000 basis points,
com arredondamento inteiro determinístico. São estimativas protegidas. Função
versionada `cohort-utility-v1`:

`G_H(q) = ceil(r_cell,95(q) × (23/20) / (1/20))`.

No P2, `r_cell,95=10`, logo G_H=230. O alvo é 5 pp; 23/20 é uma margem explícita
de engenharia/calibração de utilidade, não um teorema simultâneo de erro de razões.
Não existe neste checkout o estudo externo completo nem uma fórmula original de
G_H; a fórmula local torna explícita e testável essa margem, em vez de codificar
230 sem derivação. Ela reage ao q, alvo e margem. O p95 da pior célula foi avaliado
em N=250 nos cenários listados no artefato, incluindo cantos, arestas, balanço e
assimetria. Os resultados Monte Carlo não garantem erro máximo universal, nem
cobertura de 95% para as proporções; a única cobertura H formal citada é a de T01.

## F — correção da seleção e cobertura condicional

A: Conversations respondidas com ≥1 fallback determinístico dentro de W.
B: Conversations respondidas sem fallback dentro de W. Não respondidas ficam
fora do denominador; fallbacks repetidos contribuem uma única vez. O trimestre
soma os vetores F dos três meses imutáveis e compatíveis, sem consulta bruta.

Para cada célula trimestral, `r_F,Q` é o menor inteiro cuja cauda da soma de três
ruídos F é ≤1/40, calculada com Fractions e soma infinita exata, sem truncar o
sampler. P2: raio 29. O retângulo simultâneo tem probabilidade de conter as células
verdadeiras ≥`(39/40)^2 > .95`. Interseção com células não negativas e projeção de
`a/(a+b)` produz limites arredondados para fora em basis points. Retângulo
inviável ou denominador inferior não positivo produz `[0,1]`; nunca retém a
publicação. Esse conjunto é válido mas não informativo. Sem respostas, a taxa
populacional é indefinida: a cobertura refere-se somente a uma taxa definida,
`a+b>0`; o conjunto não comprova a existência de respostas e não se consulta o
bruto para decidir isso.

A seleção exige todos os três H e F mensais, perfis compatíveis, elegibilidade
operacional pública e **somente** `soma(H_trimestral_protegido) >= G_F`:

`G_F = ceil((2 × r_F,Q / ((3/20) × (4/5))) × (5/4))`
`= ceil(58 × 125/12) = ceil(3625/6) = 605`.

ρ_min=4/5 é hipótese de utilidade (fração respondida), nunca propriedade garantida
ou verificada nos dados privados. 5/4 é a margem do desenho aprovado. O gate usa
Fraction/ceil, com testes exatamente no inteiro, imediatamente antes/depois dele,
para parâmetros alterados e total H abaixo/no/acima do gate. Não se testa largura
F, denominador protegido F, contagem bruta ou taxa bruta para selecionar publicação.
`width_bp` sempre comunica a largura real, mesmo >1500; largura ≤15 pp é meta
probabilística sob os cenários de volume e ρ do estudo/experimento reproduzido.

Para dataset fixado D com taxa definida, seja S a seleção (H e pré-requisitos
públicos/operacionais) e C a cobertura do procedimento F. Ruídos H e F vêm de
sorteios independentes. Nem a disponibilidade dos snapshots corretos nem a
compatibilidade operacional depende do valor do ruído F. Admitindo amostragem
correta, independência, integridade e seleção operacional não condicionada aos
valores F, se P(S|D)>0:

`P(C | S,D) = P(C | D) >= .95`.

Isso é cobertura frequentista entre repetições para D fixado; não é probabilidade
posterior de cada intervalo divulgado. Operadores futuros não podem selecionar
quais publicações produzir a partir de valores privados/F observados sem nova
análise. Corrupção de registros resulta em erro de integridade, não uma amostra
estatística válida. A API exige `coverage_scope=conditional_on_publication` com
`coverage_percent=95`; nenhuma precisão máxima de 15 pp é prometida.

O contraexemplo original (10,30), q=1/2, é preservado no verificador histórico:
a seleção antiga por largura tem limite superior condicional <7% por enumeração
exata com massa omitida explícita. A mesma enumeração no mecanismo novo dá
limite inferior ≥95%; um evento H independente não altera esse limite. O gate
não sorteia nada, não consulta bruto e não consome ε adicional.

## T, cobertura operacional e retenção

São cinco categorias fixas. Uma Conversation distribui `60//k` unidades entre
k categorias distintas efetivamente autorizadas, 1≤k≤5; unknown e categorias
fora do domínio não contribuem. Sensibilidade L1=60. Para cada célula trimestral,
o limiar t satisfaz `5 × P(soma_3 DL(q_T) >= t) <= .01`. No P2 t=1640; limite
familiar exato ≈0,009997114. A prova é union bound e distribuição exata;
independência de categorias não é necessária. Categorias de entrada zero dizem
respeito ao mecanismo; isso não mede erro ou segurança semântica do classificador.

Writer técnico usa publishable_policies, epoch compatível e intervalos operacionais
certificados/habilitados cobrindo `[início da coorte, fechamento da coorte+W)`;
a revisão deve ser compatível durante toda a janela. Nenhum diagnóstico, falha
individual, existência de marca ou conteúdo estabelece disponibilidade. Domínios,
revisões, prazos públicos e configurações são rechecados sob locks antes do commit.

T v2 estabelece mark_deadline para **todos** os meses de evento potencialmente
usados (mês da coorte e mês seguinte em W=7), inclusive escopos sem marcas. O prazo
mínimo considera publicações v1 e releases T v2 imutáveis, sobrevive à exclusão do
snapshot, mantém o teto não publicado e não avança após mudanças de política.
Capture/cleanup seguem os mesmos escopos e locks; nada amplia retenção de
Conversation, Message ou Feedback. Releases mensais sustentam o trimestre futuro
sem nova captura bruta, novo sorteio ou retenção trimestral de marcas.

Tudo isso é infraestrutura. COHORT_RELEASE_APPROVED e
THEMATIC_COHORT_COVERAGE_APPROVED permanecem False, assim como as aprovações de
classificador/privacidade/liberação e flags de produção. DOMAIN_POLICIES=().
A API T permanece bloqueada inclusive em testes com writer aprovado artificialmente.
F05 precisa validar classificador, taxonomia, domínios, categorias e cobertura de
qualidade; F06–F08 e auditorias/autorizações de produção permanecem trabalhos
posteriores, sem inferir sua conclusão por esta implementação.

## Evidência reproduzível

`tests.cohort_closure_utility`: seed=19004, 20000 repetições por cenário no JSON.
Testes usam 12000 por cenário com a mesma seed. O sampler inverso/float existe
somente na simulação; produção preserva Bernoulli racional/secrets. Valores
exatos são testados com Fractions; representações decimais são informativas.
Os cenários F são N∈{605,750,1000}, ρ∈{.8,1} e taxas∈{0,.25,.5,1}.
Nenhuma simulação foi convertida em garantia universal.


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
