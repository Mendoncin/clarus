> **D-N1(a), aprovada pelo proprietário no briefing F08:** v5 é o contrato
> canônico; painel usa `/api/institution/analytics/cohorts/`. v4 permanece
> exclusivamente histórica, sem novas publicações ou reservas. As decisões
> históricas abaixo não reabrem o writer v4. Esta decisão de contrato não libera
> H/F/T, certificação, perfil ou gates de produção. Ver [F08](bk-019-f08-acceptance.md).

# BK-019 v4 — implementação e decisão de divulgação

Atualizado para R1/R2 em 2026-11-03; baseline histórico reconciliado em 2026-11-02 a partir de `feat/bk-019-product-analytcs`,
HEAD inicial `df5b12d`, árvore inicialmente limpa. A v2 publicava volumes exatos;
a v3 (`definitions_version=3`) removeu utilização/fallback e preservou Feedback.
A v4 implementa os oito itens com controle de liberação. Código entregue não é
aprovação para divulgar dados em produção. Não se afirma anonimização ou privacidade de ponta a ponta.
O [mecanismo R1/R2](bk-019-r1-r2-remediation.md) define uma garantia numérica
condicional por contribuição de Conversation/mês, com prova e exclusões explícitas.

## Estados de decisão

- **APPROVED:** direção funcional: Analytics institucional completo em Utilização,
  Qualidade e Conhecimento; acesso administrativo à própria instituição; ausência
  de históricos individuais, textos de perguntas e identidades no Analytics;
  períodos fechados, granularidade limitada, faixas e supressão. BK-017 e a
  semântica atual de Feedback permanecem autorizados.
- **PROPOSED:** faixas/limiares, orçamento/clipping do mecanismo geométrico, intervalos, política de classificação/domínio v2,
  início de calendário suportado e retenção descritos abaixo são baseline de
  implementação/teste. Não foram aceitos como garantia de segurança pelo produto.
- **VERIFIED:** propriedades sustentadas pelos testes e comandos identificados no
  [relatório de implementação](bk-019-v4-implementation-report.md). Ausência de
  volumes exatos de atividade, isolamento e mitigação de inferência são verificações distintas.
- **PENDING:** aceitação fundamentada de riscos nas fronteiras; qualidade temática
  em corpus aprovado e validação de sensibilidade; retenção definitiva e operação
  de limpeza; solução/decisão formal sobre IDs globais sequenciais (D10); revisão
  conjunta antes de qualquer desbloqueio. Nenhuma destas aprovações é presumida.

## N1: disponibilidade temática independente

A [remediação N1](bk-019-n1-coverage-remediation.md) substitui a decisão pública
por existência de falhas por histórico global de configuração operacional.
Intervalos UTC habilitados, compatíveis, fechados e certificados precisam cobrir
o mês inteiro. A ausência de eventos não cria nem prova cobertura. Configuração
corrente incompatível, gaps e períodos não certificados falham fechados.

Uma falha individual gera somente diagnóstico interno e nenhuma categoria válida;
não invalida contribuições de outras Conversations. `coverage=partial` permanece:
a fonte é o conjunto de classificações válidas capturadas, não a garantia de que
todas as perguntas foram processadas. A explicação pública é constante.

`kg-op1` versiona disponibilidade sem alterar o perfil/fingerprint/orçamento DP.
Temas de snapshots anteriores são retidos uniformemente na leitura; atividade
numérica compatível pode permanecer. Não se reescrevem snapshots nem se reamostram
meses consumidos. A certificação de frota/configuração é atestação operacional
externa, não descoberta automática de workers. Os gates continuam fechados.

## Controle obrigatório de liberação

`apps/institutions/disclosure.py` mantém os bloqueios originais de código,
`ACTIVITY_RELEASE_APPROVED=False` e `THEMES_RELEASE_APPROVED=False`. As flags Django
`CLARUS_ANALYTICS_ACTIVITY_ENABLED` e `CLARUS_ANALYTICS_THEMES_ENABLED` também
começam em `False`. Não existem rotas, campos administrativos, opções de comando
ou variáveis de ambiente que removam os bloqueios de código. A chave sozinha não
ativa divulgação. Uma futura liberação exige revisão e alteração explícita do
código, com decisão formal anexada. **Não fazer essa alteração nesta entrega.**

Para atividade, a exceção é teste isolado: módulo de configuração efetivo por ambiente
`config.settings.test`, `CLARUS_ANALYTICS_ISOLATED_TEST_MODE=True`, banco com nome
`test_*`, flags explícitas e perfil de privacidade de teste completo e válido.
Configuração de teste nunca deve ser usada para servir produção. Isso permite
verificar publicação/concorrência sem criar um mecanismo de ativação institucional.
Para temas, o modo isolado ordinário não vence as travas N2. Testes específicos
simulam aprovações explicitamente; não são aprovações reais.

Com a política fechada não se calculam contagens privadas, não se cria publicação
e retorna-se `withheld_by_policy`. Feedback continua sendo calculado ao vivo. O
comando usa a mesma função de publicação da API, sem `--force` ou `--enable`.
Revogar a flag também oculta publicações já existentes. Publicações previamente
legítimas permanecem imutáveis no banco; revogação não é exclusão automática.

## D1–D3: mecanismo numérico experimental após R1/R2

Os pisos brutos e o HMAC de suporte limitado foram removidos. Contribuições são
limitadas por Conversation/mês antes de aplicar ruído geométrico bilateral exato,
amostrado com `secrets.randbelow`. O perfil de produção é `None`: nenhum ε,
limite de contribuição, horizonte ou orçamento vinculante foi aprovado.

Cada métrica configura q racional; sua parcela ε é sensibilidade × ln(1/q).
Conversations têm sensibilidade 1; Messages e respostas têm limites separados;
fallback é subconjunto das respostas selecionadas; cada Conversation contribui
para no máximo um bin do histograma fixo de temas, de sensibilidade L1 ≤ 1.
Toda decisão numérica usa estatísticas protegidas: faixas, insuficiência,
denominador de fallback, razão e recorrência. As faixas não são limites garantidos
do volume bruto; referem-se a contribuições limitadas e ruidosas.

O fallback protege numerador e denominador separadamente, com composição
explícita. Retorna insuficiência para denominador protegido inadequado ou
incerteza excessiva para representar cinco pontos percentuais. Não se promete
utilidade em instituições pequenas nem cobertura estatística da taxa verdadeira.
O experimento mostra também falsos positivos temáticos: produto precisa decidir
orçamento/limiares/representação, sem enfraquecimento silencioso da privacidade.

A reserva persistente por instituição/mês impede outra amostragem após mudança
de definição, política, key ID ou exclusão de snapshot. Custos são compostos
entre meses contra um teto cumulativo exato; trocar o perfil não reinicia custos.
Snapshots existentes são estáveis; políticas incompatíveis ficam retidas.
Chaves HMAC antigas não participam da nova amostragem nem são geradas.

A garantia matemática se limita ao mecanismo numérico com vizinhança add/remove
de um bundle mensal completo, parâmetros/autorizações/cobertura fixos e as
suposições documentadas. Não é proteção por pessoa, da resposta HTTP completa ou
de toda a plataforma. Feedback, IDs, estados operacionais e legado ficam fora.
Ver [derivação, testes, utilidade e decisões pendentes](bk-019-r1-r2-remediation.md).

## D4–D5: Feedback e tempo

Feedback é estado atual, atribuído a mês por `Feedback.created_at`, com as mesmas
contagens/taxas e arredondamento half-even a quatro casas da v3. Seu denominador é
somente Feedback recebido. Uma mudança de avaliação modifica o mês original,
sem histórico inventado. Feedback é voluntário e não representa todos os usuários.
Seus números exatos e comentários autorizados em BK-017 são um risco auxiliar
preexistente, não prova de anonimato. O relatório BK-017 mantém os filtros próprios.

API v4 aceita apenas `month=YYYY-MM` UTC completo. `period`, `start`, `end`,
`assistant`, parâmetros desconhecidos ou repetidos retornam 400; mês incompleto ou
futuro, 400. Antes de `CLARUS_ANALYTICS_FIRST_MONTH`, 404. Baseline do calendário:
`2026-10` (histórico de atividade computável no repositório); operadores devem
revisar esse suporte na implantação, sem derivá-lo da presença de mensagens.
Sem mês: último elegível do calendário; se ainda nenhum for elegível, último mês
fechado, com `not_consolidated` quando autorizado ou `withheld_by_policy` quando
bloqueado. `available_months` contém só meses elegíveis desde o início configurado,
mesmo vazios ou com flags desligadas. Não revela meses com atividade.

## Consolidação e operação

### Decisões F01 — adotadas nesta consolidação

Estas decisões substituem a publicação no primeiro GET; não eram decisões
históricas anteriores ao F01:

- **D1:** mês elegível sem snapshot nem release retorna HTTP 200 com
  `publication.state=not_published`. Indicadores protegidos ficam indisponíveis,
  nunca zero; Feedback autorizado permanece ao vivo.
- **D2:** publicação é operação interna Clarus pelo comando `analytics_monthly`.
  Administradores institucionais consultam; painel, GET e HEAD não publicam.
  Não há endpoint/botão de publicação institucional ou scheduler novo.
- **D3:** admite-se o mês UTC da criação institucional, potencialmente parcial.
  Uma nova publicação é rejeitada se `next_month_start <= Institution.created_at`.
  Snapshots e releases históricos não são modificados, reembolsados ou apagados.

Mês fechado mais sete dias UTC completos: publicação de outubro a partir de
8/novembro 00:00 UTC. O comando usa transação durável por instituição/mês; chamadas
dentro de transação de aplicação externa são rejeitadas antes de publicar aquele
escopo. O serviço interno `publish_month` é transacional e pode ser composto por
outros serviços confiáveis; seu retorno dentro de savepoint não comprova commit
externo e jamais deve ser exposto antes dele. A linha de Institution é bloqueada
com `SELECT FOR UPDATE`; atividade institucional, autorização e elegibilidade são
revalidadas após a espera. Datas internas precisam representar o primeiro dia.
A restrição do snapshot continua instituição/mês/versão da definição.
A nova reserva de privacidade é única por instituição/mês, atravessando versões;
reserva, orçamento e snapshot são atômicos sob a mesma trava. A
publicação não contém Feedback, contagens brutas, textos ou identificadores
individuais. GET/HEAD somente leem snapshots e Feedback: não reservam orçamento,
reconciliam ledger, atualizam retenção ou avançam watermark operacional.
As consultas usam diretamente a instituição autorizada.

`available_months` permanece calendário global elegível, independente de tráfego,
e não enumera snapshots existentes nem garante elegibilidade de cada Institution.
Mês inteiramente anterior ao tenant sem publicação existente fica retido.
Snapshot incompatível e release consumida sem snapshot ficam `withheld_by_policy`,
sem outro draw. Snapshot moderno sem release verificável retorna 503 genérico,
sem reparo automático. Tombstone legado precisa já existir e ter custo `unknown`;
não autentica snapshot moderno com marcador `:kg-op1`. Releases medidas validam
perfil, fingerprint e custo persistidos sem alterar a composição matemática.

Falhas anteriores ao commit desfazem reserva e snapshot. Erro de resposta ou de
saída operacional após commit não devolve orçamento: retry reutiliza o snapshot.
Nenhuma transação SQL desfaz informação já observada externamente.

Executar, no ambiente correto, `python backend/manage.py analytics_monthly`
(ou `--month YYYY-MM`) para consolidar meses elegíveis permitidos e limpar marcas.
`--cleanup-only` apenas limpa. Não há scheduler novo. Agendar externamente a
limpeza continua sendo responsabilidade da operação. O comando fechado é um
no-op de publicação e não constitui erro; informa snapshots disponíveis/reutilizados
e tentativas ignoradas. Falhas de integridade/publicação encerram com erro genérico.
Nenhuma publicação automática durante a criação de Institution foi reproduzida;
o defeito temporal corrigido tratava de períodos anteriores à criação, não de
cobrança anterior ao INSERT institucional. Usar `migrate` no procedimento normal de
implantação; a tarefa executou migrations em bancos de teste, não em produção.

## D6–D9: temas e retenção — N2

A decisão do proprietário exige validação independente e aprovação explícita
separada antes de publicar temas. A blacklist e o resultado sintético anterior
não demonstravam segurança. O classificador genérico foi substituído por evidência
positiva de domínio, em linguagem fechada; sem um perfil revisado da dupla
Institution/Assistant ou com contexto adicional incerto, retorna unknown.
O registro de perfis de produção permanece vazio.

Além das travas anteriores, `THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED=False` e
`THEMES_PRODUCT_PRIVACY_APPROVED=False` são obrigatórias mesmo no modo ordinário
de teste isolado. Cada domínio também requer validação, aprovação e data de início
explícitas. Fixture que simula aprovação não é decisão real. As flags de atividade
e Feedback preservam sua semântica própria; esta remediação não os libera.

O campo existente taxonomy_version passa a 2 para novas capturas e para a política
completa de classificação. Marcas v1 são excluídas; snapshots temáticos v1 são
mascarados na leitura antes da validação do payload, sem apagar dados ou afetar
Feedback/utilização válidos. Não há reconstrução histórica de perguntas. O epoch
v2 é registrado na implantação por migration somente de metadados, independente de atividade; datas efetivas e de aprovação por domínio impedem
considerar elegíveis meses anteriores à revisão por simples ativação de flags.

Temas usam o histograma de uma contribuição por Conversation/mês e comparam
contagens protegidas ao limiar experimental dez, com ordenação alfabética. Não há unknown/outros, total residual, ranking,
texto ou identificadores individuais públicos. Classificação correta não basta:
a publicação precisa dos controles sobre o conjunto agregado da instituição.

Ver [política/domínios](architecture/knowledge-gap-categories-proposal.md) e
[relatório N2](bk-019-n2-remediation-report.md). APPROVED: direção funcional e
bloqueio até validação/aprovação. PROPOSED: parâmetros e perfis futuros. VERIFIED:
somente os testes documentados. PENDING: validação externa e aprovação de liberação.

### D8 / finding N2 — captura e retenção limitada

A numeração atual identifica classificação sensível como N1 (relatório histórico
com nome N2) e retenção como N2/D8. A captura possui autorização própria de servidor,
`CLARUS_KNOWLEDGE_CAPTURE_ENABLED=False`, independente de publicação e não exposta
a usuários/admins institucionais. Bloqueada, não classifica nem grava marcas; só
registra somente diagnóstico interno mensal, sem link para conversa/texto. Esse
marcador não decide disponibilidade. A captura requer também histórico operacional
compatível e revisão explícita, sem inicialização pela primeira pergunta.

Prazos PROPOSED: menor entre fechamento UTC do mês + 45 dias e primeira publicação
+ 30 dias, considerando todas as definições. São configuráveis no servidor dentro
desses limites; alteração/implantação exige confirmação de produto. Meses sem
publicação expiram também. A limpeza funciona com todas as flags desligadas,
antes de tentativas de publicação, ou diretamente via `--cleanup-only`.
A remediação F2 persiste por instituição/mês o menor prazo estabelecido; aumentos
de configuração, remoção de snapshots e outras versões não o estendem. O limite
sobrevive ao expurgo e a reinicializações. A migration `0007` preenche escopos
existentes e impede reversão que descartaria prazos já estabelecidos.

Exclusão e invalidação de cobertura são atômicas, com trava institucional
compartilhada com captura/publicação. Invalidações legadas permanecem internas;
meses prospectivos usam política temporal registrada independentemente do tráfego.
Marcas vencidas não podem ser recriadas nem
usadas para nova consolidação; meses expurgados ficam indisponíveis para temas,
sem reconstrução histórica. Conversation, Message, Feedback e snapshots existentes
são preservados. A lógica N1 e todos os bloqueios de divulgação permanecem.

Não foi instalado nem verificado agendamento de produção: expurgo físico exige
rotina externa bem-sucedida. A saída de limpeza informa `status`, `completed_at`
UTC, `deleted_marks`, `processed_scopes` e `affected_scopes`; conferir saída zero,
`status=success` e timestamp recente no log do job. `--check-retention` continua
somente leitura e verifica só os parâmetros. Consulte
[implementação, testes e procedimento operacional N2/D8](bk-019-d8-retention-remediation.md).

## D10: bloqueio de produção

[Inventário e proposta de identificadores opacos](architecture/public-identifiers-proposal.md).
O risco anterior ao BK-019 não foi aceito. Não houve migração global de IDs nesta
entrega. Divulgação sensível v4 permanece bloqueada até solução ou decisão formal
fundamentada, junto com revisão dos demais riscos pendentes.


## F04 closure — technical decisions, production still disabled

J1–J5 technically approve P2, the exact H×F×T cohort ceiling, W=7 elapsed days
plus one consolidation day, independent-H selection for F, versioned utility
formulas and always-available T01 intervals after valid H publication. These
replace the corresponding pending F04 technical choices; they do not approve
production or change the historical v4 decisions above.

[Current statistical notes](bk-019-f04-statistical-notes.md) define the exact
rational parameters and hypotheses. [Closure evidence](bk-019-f04-closure-report.md)
records implementation, mutations and regression outcomes. The production profile
is still None, all sensitive publication flags/code approvals are False, capture
remains disabled, and DOMAIN_POLICIES remains empty. W alone authorizes neither
capture nor publication. T requires F05 classifier, taxonomy, domain and coverage
quality approval and a later deliberate code change; a setting cannot release it.
F06–F08 remain separate downstream acceptance work. No complete-product or
person-level differential privacy claim is made.


## F05 — D-01–D-04 aprovadas para preparação técnica

Aprovadas: cinco tipos fixos de intenção e rótulo Tipos de lacunas recorrentes;
piloto administrativo sintético; critérios D-03 de evidência independente;
retenção D-04 por coorte consumidora. Isso não habilita produção ou certifica
uma instituição.

[Protocolo F05](bk-019-f05-evaluation.md) e
[relatório](bk-019-f05-implementation-report.md) detalham H01, digests/proveniência
e avaliação offline. Piloto: DEVELOPMENT EVALUATION — NOT INDEPENDENT CERTIFICATION.
Nenhuma evidência humana independente foi produzida por Codex; DOMAIN_POLICIES
segue vazio e gates False.


### RR-2 — decisão aprovada: aposentadoria de novos temas v4

O product owner aprovou `withheld_by_policy` para temas v4 em períodos afetados
pelo protocolo F05. Como não há prova independente de rollout que estabeleça um
intervalo legado seguro, a política fixa falha fechada em **todo o suporte v4,
desde 2026-10**, independentemente de tráfego, marcas e criação de tenant.
Migration/intervalo de captura não certifica frota. Snapshots/ledger são preservados;
a máscara de leitura não altera custos, não sorteia ruído e preserva indicadores
não temáticos. Intervalos históricos seguros exigiriam evidência verificada e
revisão explícita; nenhum gate foi aberto. A decisão histórica sobre revisões
CAPTURE_REVISION (F05-R2) permanece pendente, separada desta RR-2 já aprovada.
