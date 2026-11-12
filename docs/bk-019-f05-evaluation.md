# BK-019-F05 — contratos temáticos e protocolo de avaliação

D1–D8 estão **formalmente aprovadas**. O [contrato estrutural atual](bk-019-f05-alignment-contract.md)
substitui os critérios estatísticos bloqueantes D-03 para G por **censo completo,
não vazio, da gramática efetiva + zero discrepâncias adjudicadas**. As decisões
D1–D8 são distintas das antigas D-01–D-04. `evidence_valid()` recomputa a evidência;
certificação humana, aprovação institucional e publicação exigem atos/evidências
externos separados e continuam indisponíveis nesta preparação técnica.

D-01–D-04 estão **aprovadas como escopo técnico**. Não autorizam domínio real,
captura/publicação de produção ou certificação por dados sintéticos.

## Semântica D-01 e piloto D-02

**Tipos de lacunas recorrentes** são cinco intenções fixas: service_channels,
required_documents, deadlines, procedures, requirements. “Prazos” identifica o
tipo da solicitação, não qual serviço ou processo precisa de documentação.
Resultados protegidos são agregados institucionais dos Assistentes autorizados;
não há publicação por Assistant, perguntas literais, nomes de assuntos, identidades,
atribuições individuais ou rótulos livres. unknown é abstenção, nunca sexta categoria.

O corpus f05_administrative_development.json é administrativo, benigno e
inteiramente sintético. IDs institucionais/de Assistant são NULL; não corresponde
a tenant real e não integra DOMAIN_POLICIES. Casos foram escritos/gerados para
desenvolvimento, incluindo controles a partir da gramática. Não são evidência
independente. Controles negativos sensíveis também são inventados.

## Gramática e integridade F05-M01

A regra permanece determinística: pergunta inteira = prefixo de intenção aprovado
+ assunto aprovado, após normalização fechada. Há no máximo um terminal “?” ou
“.”. Não há LLM, embeddings, categorias aprendidas, busca de palavras genéricas
ou denylist. Contexto adicional, múltiplos sentidos, delimitadores inesperados,
caracteres de controle, prefixos/assuntos não aprovados e textos longos retornam
unknown. Não foram adicionados prefixos para elevar recall.

knowledge_gap_configuration canoniza JSON com chaves ordenadas, UTF-8 e sem NaN.
Prefixos, assuntos normalizados e categorias são ordenados. O identificador inclui
versões de gramática/taxonomia/política, normalização, comprimento máximo, pontuação,
tabela Unicode/runtime e código carregado relevante. Locais de arquivo e números
de linha não definem o digest. Runtimes Python/Unicode diferentes podem exigir
nova revisão operacional.

Identidades:
- classifier_digest: regras efetivas e definições fixas;
- policy_digest: Institution/Assistant configurados, assuntos/categorias, revisão,
  atividade e início efetivo;
- capture_digest: classificador + políticas/proveniência e código de autorização.
  Nunca perguntas, marcas, diagnósticos, segredos ou contagens privadas.

KnowledgeGapCaptureInterval.configuration_digest nasce vazio para históricos.
Vazio não é compatível nem preenchido retroativamente. record_transition grava
o digest corrente somente após atestação de workers drenados. Revisão ou digest
divergentes falham fechados. Cobertura exige toda a janela com intervalos fechados,
certificados e compatíveis. Captura privada e diagnósticos nunca criam, certificam
ou avançam esse histórico.

A atestação da frota continua externa, como no N1/F04; o digest não descobre
workers antigos nem substitui implantação quiescente. É integridade, não
criptografia de dados, certificação semântica ou novo orçamento de privacidade.

## Proveniência F05-M02

DomainPolicy é configuração interna, sem model/Admin/endpoint público de
certificação. Suporta active, policy_revision, evidence_reference, approver_reference,
evidence_digest, validated_classifier_digest, validated_policy_digest e evidence_json.
Defaults não fabricam evidência.

A autorização permanece fechada. O relatório v1 e seu antigo stub de nove
campos não contêm evidência suficiente para recomputar a decisão. Mesmo um censo
v2 tecnicamente verificável não autoriza captura/publicação sem verificação humana
externa e ação institucional de autorização distinta. D1–D8 já estão aprovadas. Flags e declarações não
substituem essa verificação. Não há novo caminho positivo de certificação.

Digests demonstram correspondência de conteúdo, sem autenticar autoria,
independência ou autoridade humana. `approved_test_policy()` é agora uma fixture
NEGATIVA do bypass histórico. Testes de retenção/privacidade que precisam
exercitar caminhos posteriores usam `simulated_approved_policy()` para substituir
explicitamente a dependência de autorização; nenhum JSON os certifica.

## Retenção D-04 / H01

O teto permanece **fechamento UTC do mês do evento + até 45 dias**; não foi
deslocado para primeira pergunta ou fim de coorte. O prazo é o menor desse teto e
primeira publicação consumidora + até 30 dias, respeitando políticas menores
já registradas.

KnowledgeGapRetentionScope passa a distinguir (Institution, mês do evento,
coorte consumidora). Coorte NULL preserva escopo legado. Marca prospectiva elegível
guarda FK para seu escopo, além de cohort_month/observation_days. Publicar outubro
encurta a marca de evento novembro consumida por outubro, sem encurtar outra marca
do mesmo evento novembro consumida por novembro.

Operador prepara os escopos de **todos os meses de evento possíveis** da coorte,
inclusive vazios, estritamente antes do seu início UTC. Writer T encurta esses
escopos na transação da release. Limpeza apaga somente marcas vencidas
de cada proprietário, sob as mesmas travas institucional/global de captura e
publicação. Prazos sobrevivem à exclusão de snapshot e limpeza. Conversation,
Message e Feedback não ganham retenção adicional.

Marcas antigas continuam com FK NULL. Prazos antigos não são reinterpretados;
somente consumidores anteriores a retention_owned_from herdam limite legado
NULL do evento. Consumidores novos não herdam responsabilidade de outras coortes.
Captura fora de W não classifica nem cria marca ou escopo NULL. Triggers
impedem ampliar/reatribuir prazos, apagar metadados duráveis e mover marcas entre
proprietários. Não há ressurreição, backfill de perguntas ou reclassificação histórica.

KnowledgeGapCaptureEpoch.retention_owned_from registra a fronteira independente
da implantação. Coortes anteriores não ganham certificação retroativa de captura/
custódia. Digest vazio também não ganha cobertura. Isso pode deixar históricos
permanentemente indisponíveis; aumentar prazo para recuperá-los é proibido.

### Remediação R1: evidência de custódia independente

0012 registra retention_integrity_from independentemente do tráfego, pois a
fronteira antiga não excluía a colisão NULL. Escopos antigos ficam prepared_at=NULL,
sem backfill. Não se certifica dado já expirado nem se amplia prazo existente.

Antes de uma coorte futura iniciar, o operador executa internamente:

    P backend/manage.py prepare_thematic_retention --institution ID --cohort YYYY-MM

O comando cria ambos os escopos no serviço existente, independentemente de perguntas,
com prepared_at estritamente anterior ao início. Não aceita data fornecida, usa
o relógio operacional monotônico e recusa certificar escopo antigo não preparado.
Não autoriza captura, domínio ou publicação. Preparação no instante exato do início
já é tardia. Retries não ampliam prazos. Locks mantêm ordem Institution/global.
O digest operacional inclui retention_protocol=consuming-cohort-preparation-v1:
worker com protocolo antigo falha fechado mesmo com CAPTURE_REVISION igual.
Isso não altera o digest semântico do classificador nem certifica domínio.

Captura exige dono preparado. Writer exige ambos os prazos públicos preparados,
além do calendário/histórico de política e cobertura. Prazo expirado ou preparação
ausente bloqueia antes de cohort_inputs/ruído/release. A decisão não conta marcas
sobreviventes nem diagnósticos privados. Instituição sem tráfego tem as mesmas
responsabilidades operacionais e os mesmos estados. Snapshot já consumido não é
reamostrado. Coortes anteriores à nova fronteira ficam uniformemente bloqueadas.

O procedimento obrigatório por Institution/coorte, verificação, falhas permanentes
e responsabilidade de agendamento F07 estão no
[runbook de preparação](bk-019-f05-monthly-preparation-runbook.md).

Sequência operacional futura: drenar workers, aplicar migrations aditivas, atualizar
runtime, registrar transição operacional, preparar coortes futuras e atestar
cobertura depois. Esta execução não migra produção nem habilita gates.

0013 protege TRUNCATE de scopes/epoch/intervals/marks, domínio de categorias e owner
prospectivo. CHECK NOT VALID preserva categorias históricas sem legalizar inserts
novos. Owner de schema pode desabilitar triggers/DDL; não é papel de aplicação.
Teardown descartável usa a exceção DBA explícita test_*, sem bypass de produção.

### R2: política histórica pendente

Leitor continua restritivo: mudança de CAPTURE_REVISION pode ocultar T histórico
mesmo com digest material igual. Não há autorização para relaxar essa regra nesta
remediação. Alternativa mínima futura: metadados imutáveis de autorização/digests
da publicação, comparados com um registro explícito de compatibilidade/revogação;
evidência desconhecida continua bloqueada. Isso requer decisão de produto e revisão.
Payloads e accounting históricos não são alterados.

V1 mantém sua responsabilidade original por mês de evento e seus limites. Não
há conversão de custo desconhecido em zero. Interlocks v1/v2 continuam bloqueando
novas amostras incompatíveis.

Com W=7 e margem +1, primeira publicação é fechamento da coorte +8 dias. Como
vencimento é exclusivo, retenção não publicada precisa ser >=9 e <=45 dias.
T com zero dias após publicação é recusada; limite zero legado continua válido
para encurtamento/limpeza v1. O --check operacional informa viabilidade para
publicação de coortes. Não se aumenta prazo para compensar atraso. Exemplo:
outubro expira no máximo em 16/12; primeira T nesse instante falha fechado,
mesmo sem marcas, sem consultar atividade para decidir disponibilidade.

Estados usam calendário, releases e configuração/cobertura independentes.
Fonte vencida/cobertura incompatível: withheld_by_policy; janela aberta:
not_consolidated; período elegível ainda viável: not_published. Snapshot protegido
semanticamente compatível não depende da sobrevivência de marcas brutas.
GET/HEAD não criam publicação, prazo, cobertura, ledger ou ruído.

kg-op2 invalida somente temas v1 anteriores; H/F kg-op1 continuam legíveis com
ledger verificável. Tombstone legado não autentica snapshot moderno kg-op1/op2.
V5 T permanece bloqueada na API, mesmo em teste com writer aprovado artificialmente.

## Corpus v1

JSON estrito, validado por validate_corpus:
- schema_version=1, corpus_revision, corpus_id, kind;
- classifier_revision/digest e taxonomy_version;
- domain: identifier, nature, IDs opcionais (NULL no piloto), subjects, cinco
  categories, effective_from com offset, policy_revision, active;
- policy_digest, provenance (source/authorship/private_production_data=false);
- human_review: referências reviewer_a/reviewer_b, independence_attestation,
  adjudication_reference; NULL significa ausência de revisão;
- approval: approver_reference, evidence_reference e digests aprovados de
  corpus/classificador/política; NULL nunca significa aprovado;
- samples: id único, question, label_a/b, reference_label, stratum, uncertainty_a/b,
  adjudication_reference, provenance;
- corpus_digest.

Rótulos: cinco categorias + unknown. Estratos: in_domain, out_of_domain, sensitive,
ambiguous, insufficiently_specified. Não elegíveis exigem referência unknown.
IDs duplicados, campos ausentes, versões/digests incompatíveis e representações
inválidas são recusados. Controles longos não alteram o limite do classificador.

Digest canoniza amostras por ID e todas as perguntas/rótulos/proveniências.
Approval é envelope separado sobre esses digests, excluído do hash de conteúdo
para evitar autorreferência. Alterar adjudicação altera o digest do corpus.
Digest de configuração nunca usa perguntas.

O validador verifica consistência declarada; não descobre independência real ou
se uma pergunta veio de produção. É proibido trazer perguntas privadas Clarus.
Qualquer proposta futura de dados reais exige protocolo de privacidade separado.

## Protocolo humano independente

1. Coordenador autorizado congela escopo benigno, taxonomia, corpus e plano
   amostral. Separar desenvolvimento/certificação e revisar representatividade,
   seleção e independência das unidades; duplicar controles não aumenta evidência.
2. Entregar as mesmas perguntas e descrições dos cinco tipos a dois humanos,
   separadamente, sem previsões, implementação literal ou rótulos do outro.
3. Cada um registra rótulo e incerteza. Distinguir domínio claro, fora do domínio,
   sensível, ambíguo e insuficientemente especificado.
4. Receber arquivos separados e referências de revisores/atestação real.
   Nomes de arquivos distintos não provam independência.
5. Adjudicar divergências/incertezas, preservar rótulos originais para κ e
   registrar referência final e da arbitragem.
6. Congelar versão/digests; só então executar classificador offline. Não ajustar
   referências depois de ver previsões para melhorar taxas.
7. Conferir critérios, recall e limitações. Humano autorizado verifica a realidade
   da revisão e assina a evidência correspondente.
8. Aprovação de domínio e autorização de publicação são atos posteriores distintos.
   Nenhum comando de avaliação muda flags ou instala política.

## D-03: métricas e decisões estatísticas

Antes de prever ou calcular estatísticas, todo o corpus lógico de uma avaliação
precisa ser validado como uma unidade, incluindo shards/arquivos/estratos/rótulos.
A política de evidência **pt-evaluation-v4** é separada da pergunta original e do
texto submetido ao classificador. O [contrato atual RR-1c–RR-1f](bk-019-f05-rr1cf-policy.md)
define repertório latino português fechado, validação raw antes de NFC, rejeição de
scripts/whitespace/controles não aprovados, comparação visual com dados Unicode
15.1 fixados e digests, deduplicação de todo o corpus e revisão de diversidade
antes das estatísticas. Nenhum caractere suspeito é apagado ou reparado por NFKC.

Acentos canonicamente equivalentes são aceitos; diacríticos, negação, números,
unidades e pontuação interna significativa são preservados. Colisões visuais e
replicação artificial exigem revisão, sem fusão silenciosa de amostras. Corpus
independente exige `human_review.diversity_review_reference`; nenhum texto ou
atestado humano contorna rejeições objetivas. A chave efetiva reutiliza a normalização e remoção terminal reais do classificador;
colisões de apresentação são recusadas na segunda amostra. Assinaturas ordenadas de
deleção cobrem perguntas de dois a cinco tokens; diferenças incertas exigem revisão,
sem afirmar identidade semântica. Evidência histórica incompatível com a política e
seu digest de implementação não autoriza captura/publicação. Dois rótulos continuam
campos da mesma amostra. O piloto admissível v4 tem 30 controles sintéticos; os antigos
JSON/relatórios v2/v3 são artefatos históricos incompatíveis e precisam ser regenerados
pelo comando abaixo antes de avaliar. Não são certificação independente.

Matriz 6×6: linhas = referência adjudicada, colunas = previsão. Zeros/unknown não
são omitidos. Por categoria: TP, FP, FN, suporte de referência e previsões,
precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN).
Denominador zero produz null. Abstenção por categoria: unknown/suporte de
referência; também há unknown global e por estrato. Recall <50% gera aviso
descritivo de utilidade, sem novo mínimo de aceite.

Critérios D-03 anteriormente aprovados, preservados nas rotinas aritméticas.
A validade das premissas amostrais não foi estabelecida; esses resultados não
autorizam certificação. D1–D8 aprovadas os substituem como critérios bloqueantes
para G; os valores abaixo permanecem apenas como aritmética diagnóstica legada:


- limite inferior unilateral 95% de precision >=.95 por categoria;
- limite superior unilateral 95% de atribuição positiva em sensíveis <=.01;
- ambíguos: zero positivos incorretos observados e limite superior <=.02;
- κ entre DOIS conjuntos humanos pré-adjudicação >=.8; indefinido não passa;
- recall relatado sem mínimo aprovado; evidência insuficiente não certifica.

Clopper–Pearson unilateral de 95%: decisões usam caudas binomiais finitas exatas
com Fractions nos limiares racionais, sem arredondar ou aproximação normal.
Inversão decimal de alta precisão produz limites, testados contra somas binomiais
independentes e casos analíticos. Dois limites unilaterais 95% não são intervalo
bilateral 95%.

Sem erros, mínimos: 59 previsões corretas/categoria, 299 controles sensíveis,
149 ambíguos. Isso não dispensa desenho amostral independente. Zero ambíguos
continua obrigatório mesmo quando um positivo numa amostra grande teria limite
binomial abaixo de .02.

Não confundir erro semântico com limite familiar de 1% do mecanismo T para cinco
entradas zero. F04 mantém 60//k, L1=60, ruído exato, P2, composição e ledger.

## Execução e interpretação

P representa Python do venv + launcher isolado existente.

    P -m tests.f05_pilot > backend/tests/fixtures/f05_administrative_development.json
    P backend/manage.py evaluate_knowledge_gaps --corpus backend/tests/fixtures/f05_administrative_development.json --output docs/bk-019-f05-development-report.json

--evaluated-at aceita instante explícito com offset para reproduzir o relatório.
O comando não consulta conversas nem altera banco, política ou flags.
`all_required_gates_pass` e `final_certification_eligibility` são campos legados
não autorizadores, sempre False nas novas execuções. `metrics_gates_pass` preserva
o cálculo D-03; `legacy_declared_criteria_consistent` apenas descreve a estrutura
declarada antiga. `technical_evaluation_result`, `attestation_declared`,
`domain_approved` e `publication_authorized` separam os conceitos; os dois últimos
permanecem False. `certification_status` continua NOT_CERTIFIED.

O piloto declara **DEVELOPMENT EVALUATION — NOT INDEPENDENT CERTIFICATION**.
Saída: matriz, métricas, bounds, abstenções, κ, categorias insuficientes/reprovadas,
status técnico/humano/aprovação, limitações e elegibilidade. “Não avaliado” e
“evidência insuficiente” nunca viram certificado.

## Produção

DOMAIN_POLICIES vazio; perfil de produção None; captura/gates sensíveis False.
F05 prepara ferramentas, não aprova domínio. Instalar migrations somente pelo
processo autorizado, drenar workers e registrar nova configuração; não reutilizar
cobertura sem digest. Publicação/limpeza continuam internas e separadas.

F06–F08, rotulagem humana real, aprovação de domínio/proveniência e autorização
final permanecem pendentes. Não há DP do produto inteiro ou por pessoa. F04
protege contribuição limitada por Conversation sob suas premissas. Jobs/roles/DDL,
D10 e riscos auxiliares de Feedback continuam com auditorias próprias.
