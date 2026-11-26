# BK-020 — E-F08: consolidação e encerramento técnico documental

## 1. Executive Summary

**READY FOR INDEPENDENT REVIEW.** Entrega documental T01–T04 sobre `bcffa557bf44846fe1b06d9b837d332f85f256b5`. Estado do encerramento: **Encerramento documental proposto — aprovação independente pendente**. A E-F08 permanece pendente de revisão independente do Claude Code.

A preparação técnica implementou A–D e H4 E-F01–E-F06, com as remediações autorizadas identificadas abaixo. As revisões históricas aprovaram esse escopo com limitações. A auditoria geral não encontrou HIGH/MEDIUM abertos; essa conclusão pertence à auditoria histórica, não a uma nova auditoria funcional E-F08. A E-F08 registra decisões posteriores, reconcilia o backlog e propõe o encerramento limitado. Não executa RAG, OpenAI, canários reais, holdout ou avaliação paga.

O estado pretendido é `APPROVED SCOPE CLOSED WITH DEFERRED OBLIGATIONS`, **somente após aprovação independente da E-F08**. Não significa validação empírica, baseline aprovada, publicação, produção, atestação histórica, comparabilidade entre commits distintos ou aceitação institucional externa dos riscos.

## 2. Autoridade, fontes e categorias de evidência

Ordem aplicada: decisões formais deste briefing; [PHASE_E.md](PHASE_E.md); estado real no commit-base; relatórios A–D; relatórios H4 e C01/C02; E-F05-C01; auditoria geral; histórico/backlog. Nenhum `AGENTS.md` aplicável foi encontrado nos ancestrais ou no novo worktree. A solicitação explícita de arquivo Markdown determina a entrega local.

| Categoria | O que sustenta | O que não substitui |
|---|---|---|
| Decisão formal do responsável pelo projeto | Autorização e escopo; quatro decisões E-F08 no briefing desta execução | Revisão independente, evidência empírica ou autoridade institucional externa |
| Revisão técnica independente | Veredito e findings delimitados ao delta revisado | Decisão de produto, baseline ou operação |
| Commit Git | Alterações e proveniência dos objetos disponíveis | Aprovação, assinatura do produtor da run ou atestação da execução |
| Teste executado | Propriedade exercitada no ambiente/rodada identificados | Generalização empírica ou teste omitido |
| Documento histórico | Entendimento, execução e limitações daquela etapa | Estado vigente sem reconciliação temporal |
| Aprovação institucional externa | Exigiria evidência e autoridade específicas | Não foi fornecida nem derivada de digest/commit/revisão |

As revisões integrais abaixo **não foram encontradas como arquivos versionados no repositório**. Seus blocos finais de texto foram localizados nas transcrições locais externas do Claude; foram consultados os trechos de veredito, findings e validação pertinentes, somente para leitura. A referência usa sessão UUID, linha JSONL (contada a partir de 1), bloco textual 0 e SHA-256 dos bytes UTF-8 do texto extraído. Não se publica transcrição, caminho absoluto privado, assinatura ou link inexistente. O digest demonstra integridade desses bytes, **não autenticidade do conteúdo ou aprovação institucional**. Os logs brutos e todos os artefatos privados dos testes históricos não foram revalidados integralmente nesta E-F08.

### 2.1. Registro das revisões externas consultadas

| ID | Sessão / linha / bloco | SHA-256 UTF-8 | Uso e resultado histórico |
|---|---|---|---|
| R-H4 | `6fcb45e1-7eea-4fcf-977b-1b554644d339` / 253 / 0 | `2f3c121be23354a9ece00db7f7a19c25c6be7f50feaf664ef83d53e54a4c58df` | Pré-análise H4; diagnóstico estrutural |
| R-A | `c9823d30-374f-443a-91d3-daf82ddf6cc6` / 491 / 0 | `7490c595c98ac7df315ce110f4c088bed21ed1411e843e512bf3b2d158407ea8` | Fase A, segunda remediação; aprovada com limitações metodológicas |
| R-B | `c9823d30-374f-443a-91d3-daf82ddf6cc6` / 765 / 0 | `db2458a35b22177d58d09be32e4965ccba4649a4b7e6f70c38e4dd015f7059cc` | Fase B; aprovada com limitações metodológicas |
| R-C2 | `c9823d30-374f-443a-91d3-daf82ddf6cc6` / 1839 / 0 | `3ca300ad66c8b80d8ba8e0639cc2560dbe75a58699eb27239cabec75def9bceb` | C.2; aprovação com limitações e hardening fechado |
| R-D | `e0ca69f6-f3ce-4012-a062-c7734824d879` / 728 / 0 | `f5d0ad3fef000a089a607300cecd0ab47a8e7f4ac5051bfdcb60ba180cc8a4a0` | D+D.1+D.2; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F01 | `6fcb45e1-7eea-4fcf-977b-1b554644d339` / 415 / 0 | `c06330ef658e72205f8c631d3b2b788d77ff55e14838608dc48e190e14199c1b` | E-F01; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F02 | `6fcb45e1-7eea-4fcf-977b-1b554644d339` / 903 / 0 | `8261c1f65633a35fae899e8e2143fd6cdbe7d5d94a73814480f6b48d0ad50ce7` | E-F02; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F03-C01 | `08e3b541-97a0-435a-abba-e0b218371ab5` / 539 / 0 | `5d287683008bf3b557b29332be289924052f3879535598635028a92de11c3faf` | C01; CHANGES REQUIRED, C01-H01 temporal |
| R-F03-C02 | `d4a8da5b-897f-46df-8454-31542fde0d07` / 538 / 0 | `eac171f2f954756f6d15a3a4f18880e7b0972dfdab7b6997aa8e17aa8477f5e2` | C02; fechamento técnico com limitações |
| R-F04 | `5c210037-1e5d-4710-b468-47f3949401fc` / 612 / 0 | `d62cb4fe3f9c1848877fb456fb718d95f58ea73f7d711f234af6473f268e6e28` | E-F04; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F04-C01 | `554ebb13-1c9b-48f4-9e95-2be4d610375b` / 550 / 0 | `fd6dbf39b69b45cea83686ffc7a70815598929d82b4330d08abcc2635fcd3a89` | C01; CHANGES REQUIRED documental |
| R-F04-C02 | `17e9218e-5b02-4711-af56-fa8fa83d5eca` / 207 / 0 | `26dae3b181c7f4f758ede131ff2198ac3237e983559cb83bddf009e61c14dd3f` | C01+C02; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F05 | `1f7dd7a6-7e42-4a9c-8249-362280e60f46` / 748 / 0 | `6729045ff4d5858febf61e17ec161b1e60982c35cc10c8ff77a48a3ef4b58dac` | A1; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F06 | `a23fb337-ddbe-459a-b54e-b4f963359a98` / 439 / 0 | `6cb62ac05f9145adc94d900b4443670593869b8a6f66608a4d5adc752f122360` | S3; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-F05-C01 | `c19baff3-5848-496a-9c89-a02e7cfa3e21` / 514 / 0 | `11cdb69e9720e82e469b7ef647601a5d96b8d708b08a8d4ad672e88e88a0dbfe` | C01; APPROVED WITH DOCUMENTED LIMITATIONS |
| R-GERAL | `731654f6-923f-41cc-8723-41a5a952102f` / 375 / 0 | `8d44d487f7b5b0d07db8ee63db6d67d3c154982461569c8ec4962b2c6fa20604` | Auditoria final; READY FOR PR WITH DOCUMENTED LIMITATIONS; encerramento então incompleto |

O registro cobre textos de veredito, não uma auditoria de autenticidade do sistema de transcrições. D-N04/D-N05 têm ratificação registrada no relatório E-F03 §3 e corroborada pela auditoria R-GERAL; o briefing original dessas decisões não está versionado. As quatro decisões atuais têm autoridade direta no briefing E-F08, e não são inferidas das recomendações da auditoria.

### 2.2. Documentos versionados usados

- A: [PHASE_A_REPORT.md](PHASE_A_REPORT.md), [PHASE_A_REMEDIATION_REPORT.md](PHASE_A_REMEDIATION_REPORT.md), [PHASE_A_SPAN_REMEDIATION_REPORT.md](PHASE_A_SPAN_REMEDIATION_REPORT.md), [README.md](README.md) e [METHODOLOGY.md](METHODOLOGY.md).
- B: [PHASE_B.md](PHASE_B.md), [PHASE_B_REPORT.md](PHASE_B_REPORT.md).
- C: [PHASE_C.md](PHASE_C.md), [PHASE_C_REPORT.md](PHASE_C_REPORT.md), [PHASE_C_HARDENING_REPORT.md](PHASE_C_HARDENING_REPORT.md), [PHASE_C_C2_REPORT.md](PHASE_C_C2_REPORT.md).
- D: [PHASE_D.md](PHASE_D.md), [PHASE_D_REPORT.md](PHASE_D_REPORT.md), [PHASE_D1_REPORT.md](PHASE_D1_REPORT.md), [PHASE_D2_REPORT.md](PHASE_D2_REPORT.md).
- H4: [PHASE_E.md](PHASE_E.md), [PHASE_E_F02_REPORT.md](PHASE_E_F02_REPORT.md), [PHASE_E_F03_REPORT.md](PHASE_E_F03_REPORT.md), [PHASE_E_F04_REPORT.md](PHASE_E_F04_REPORT.md), [PHASE_E_F05_REPORT.md](PHASE_E_F05_REPORT.md), [PHASE_E_F06_REPORT.md](PHASE_E_F06_REPORT.md).

As seções citadas abaixo existem nesses documentos; referências por § são textuais, sem presumir âncoras automáticas de renderizadores. Nenhuma consulta remota/fetch foi feita. Fonte sem comprovação direta seria marcada **não verificado independentemente por evidência do repositório**; as revisões externas são explicitamente identificadas como externas, mesmo quando efetivamente localizadas.

## 3. Escopo original e evolução arquitetural

BK-020 estabeleceu T01–T03 (dados, evidências e comportamento esperado), T04–T07 (métricas determinísticas), T08 (execução/relatórios), T09 (comparação) e T10 (candidatos a regressão, com interpretação humana). A Fase E do roteiro original incluía juiz LLM opcional, canários e calibração: ver relatório A §22 e contrato B, além da auditoria R-GERAL §B. Essas atividades não se tornam concluídas pelo desenvolvimento de H4.

Sequência: **E+E.1 rejeitada → reconstrução H4 → E-F01–E-F06 aprovadas nos escopos posteriores → E-F08 documental**. E+E.1 tentou fundamentar identidade no fecho de imports dentro do runtime Django. A pré-análise R-H4 demonstrou que inicializadores, `ready()`, signals, logging e monkeypatch podem influenciar pontuação sem serem capturados por fecho AST finito. H4 separou captura, observações congeladas, scorer puro em processo próprio e decisão de comparabilidade. D-N01/02/03/08 autorizaram essa reconstrução a partir de `ff07f4b`, preservando o delta rejeitado no original.

A implementação rejeitada não é entrega aprovada nem foi migrada. Seu relatório untracked no original é apenas referência histórica já descrita em PHASE_E §3; nesta execução foram lidos somente metadados e hashes dos 14 arquivos, sem transportar seu conteúdo. E-F03 teve conclusão inicial pelo mesmo agente que completou sua implementação; isso não era revisão independente. Auditorias seguintes exigiram C01 e C02, antes da aprovação R-F03-C02. E-F04-C01 também recebeu CHANGES REQUIRED documental antes da C02. Os estados históricos permanecem nos documentos originais.

EF05-D01–D05 reduziram E-F05 à alternativa A1; EF06-S autorizou S3, e D-N06-B adiou `/2`. São alterações aprovadas de escopo, não falhas de entrega desses escopos. A integração originalmente atribuída à E-F05 permaneceu sem implementação e agora recebe adiamento formal no briefing E-F08. Não se convertem guardas da S3 em integração positiva.

## 4. T01 — decisões formais posteriores

### 4.1. D-N09: aceitação limitada, contextual e não transferível

O responsável pelo projeto aceita os riscos residuais conhecidos **exclusivamente para encerrar a preparação técnica H4 implementada**, condicionado à revisão independente favorável da E-F08. A decisão remove o impedimento decisório de aceitação de riscos para esse encerramento; não elimina os riscos nem aprova integralmente a plataforma.

Abrangência: captura no runtime Django; identidade do SUT sem atestação da execução efetiva; proveniência histórica autodeclarada; modelo de host controlado; dependências ambientais e de extração; provider externo não determinístico; integridade de execução não universalmente demonstrada; corpus sintético; ground truth sem revisão humana completa; limitações do holdout; LIMITED adiado; política definitiva de retenção/compartilhamento pendente.

D-N09 **não autoriza** atestação histórica, comparabilidade metodológica entre commits distintos, comparação de versões arbitrárias do RAG, validação empírica, aprovação de baseline, publicação, produção, autorização institucional externa ou aceitação operacional por autoridade institucional não envolvida. Não se transfere automaticamente para produção. O vínculo entre demonstração, limite e obrigação futura está no §10.

### 4.2. Adiamento do roteiro original

| Entrega | Estado formal atual | Efeito e obrigação de retomada |
|---|---|---|
| Juiz LLM opcional | Formalmente adiado; não implementado | Não cancelado definitivamente. Retomada exige escopo/autorização próprios. Métricas determinísticas não substituem todas as avaliações que poderiam exigir juiz LLM. |
| Execução real/paga de canários | Formalmente adiada; não realizada neste encerramento técnico | Fakes, testes sintéticos e golden não são execuções reais/pagas nem evidência empírica do provider. Retomada exige autorização própria e controles operacionais. |
| Calibração humana e empírica | Formalmente adiada, sem dispensa definitiva | Continua necessária onde aplicável para conclusões empíricas, métricas não determinísticas, revisão de ground truth, calibração, decisões bloqueantes e baselines conforme contratos futuros. |

**Adiamento formal não equivale a conclusão nem dispensa definitiva.** O fechamento técnico limitado pode ser proposto, mas conclusões dependentes dessas atividades continuam não autorizadas.

### 4.3. Integração H4/T09/T10

**Formalmente adiada; não implementada.** E-F02 isolou o scorer; E-F03 o identificou; E-F04 implementou reavaliação offline; E-F05 implementou uniformidade A1; E-F06 preservou compatibilidade/guardas S3. Isso não implementa consumo positivo H4 pelo comparador.

A **governança técnica do backlog Clarus** acompanha a obrigação. **Não existe feature futura de implementação autorizada neste momento.** Não se atribui ID, prazo ou responsável individual. Retomada exige escopo próprio, aprovação arquitetural, consumidores considerados e contrato adequadamente versionado se a semântica mudar. D-N06-C não pré-aprova esse desenho.

`comparison/1` permanece intacto; G10 restritivo; `verified_same_clean_commit` conserva a semântica histórica de um único commit limpo declarado. `/2` continua adiado. Evidência H4 não promove comparabilidade. No A1: `methodological_comparability = not_assessed`. **Uniformidade da reprodução das avaliações não prova que baseline e candidate possuam SUT metodologicamente comparável.**

### 4.4. E-F08 e decisões preservadas como pendentes

E-F08 autoriza somente T01–T04 documentais e validação proporcional. Não muda contrato, código ou teste. D-N10 continua **não aprovada**: seu conteúdo exato em PHASE_E §18 é decidir **quais features serão obrigatórias antes da primeira baseline**; a recomendação da pré-análise não autoriza baseline. Não se confunde essa decisão com D-N09.

Continuam pendentes: PD-09 (processo/autoridade/aprovação formal de baseline); PD-10 definitivo (retenção/compartilhamento/publicação); integração sem feature; futura semântica versionada; validação empírica; revisão humana/calibração necessárias; autorização de holdout sob E-D08; LIMITED sob E-D02; requisitos de produção. O núcleo restritivo PD-10 permanece obrigatório. E-F00 não foi autorizada; E-F07 continua opcional, sem implementação autorizada por esta entrega.

## 5. T02 — matriz de rastreabilidade do escopo implementado

Os commits abaixo foram resolvidos em objetos locais e conferidos como ancestrais da base. Veredito significa o registro externo indicado, não o texto pré-revisão ainda presente no relatório. “Fechado com limitações” refere-se à fase/feature histórica; não ao encerramento E-F08.

| Conjunto / objetivo original | Efetivamente implementado / decisão de escopo | Contratos preservados | Revisão / commits locais pertinentes | Evidência documental; remanescentes; estado técnico |
|---|---|---|---|---|
| A — corpus/dataset/validação T01–03 | Corpus sintético, casos, evidências, validação e duas remediações; D-25 e regra de sobreposição de spans | Corpus 1.0.0; dataset 2.0.0/schema v2; 48 casos, dev36/holdout12; hashes e histórico | R-A: APPROVED WITH DOCUMENTED METHODOLOGICAL LIMITATIONS; `a1d1394`, `39de92f`, `489a020`, `55352e9`, `5b5930d`, `7df68a8`, `9b4e280` | Relatórios A e span §§13–20; humano/representatividade/holdout pendentes; fechado com limitações |
| B — métricas T04–07 | Retrieval, fontes, groundedness determinístico e answerability conservadora; sem juiz LLM | D-25, grupos required/supporting/adversarial, denominadores e inconclusividade | R-B: aprovada com limitações metodológicas; `4f189ce`, `703bae8`, `82a0549`, `77b5b05` | Contrato B e relatório §§7–19/23–24; sem calibração real; fechado com limitações |
| C — execução e relatórios T08 | Corpus isolado, runner, orçamento, run/1; hardening C.1 e C.2 após reprovação intermediária | Isolamento institucional; D-21/22; atomicidade/proveniência/retries | R-C2: aprovada com limitações, hardening fechado; `93374a6`, `c69298b`, `61bdd10`, `e5f6111`, `44881d0`, `1b060a3`, `39fc8ea` | Relatórios C/hardening/C.2; DB opt-in e ambiente; sem smoke pago; fechado com limitações |
| D — comparação T09 e candidatos T10 | Comparador offline, D.1 F-01–06 e D.2 F-07–09; julgamento final humano | comparison/1, D-17/18/19, G10, elegibilidade por dimensão, LIMITED adiado | R-D: APPROVED WITH DOCUMENTED LIMITATIONS; `7c2e2c4`, `9593375`, `cc26275`, `ff07f4b` | Contrato D e relatórios D/D.1/D.2; baseline e severidade humanas; fechado com limitações |
| E-F01 — fronteira arquitetural | H4 documental, D-N01/02/03/08; substitui E+E.1 rejeitada | A–D, captura distinta de pontuação e comparabilidade | R-F01: APPROVED WITH DOCUMENTED LIMITATIONS; `98028d8` | PHASE_E §§7–19; não certifica host/SUT; contrato aprovado |
| E-F02 — scorer puro isolado | Preparação e pontuação no filho, protocolo privado, falha sem fallback | Semântica B/C e golden histórico, run/1 e comparison/1 | R-F02: APPROVED WITH DOCUMENTED LIMITATIONS; `b4a03d5`, `b9be554` | Relatório E-F02 §§8/16–24/28; timeout sob carga, plataforma; fechado com limitações |
| E-F03 — identidade do scorer | Inventário/origens/bytes/Git/ambiente; D-N04/05 ratificadas; inclui C01/C02 | evaluation separada, VERIFIED delimitado ao host controlado | R-F03-C02: fechamento técnico com limitações; `06861e8`, `bb79256`, `b16b92f`, `38a1d93`, `a3ca2e6`, `b77ce5d` | Relatório E-F03 §§3/6/29/34–35; M-01 e I-01; fechado com limitações após C02 |
| E-F04 — reavaliação offline | Adapter B e produtor finito, ND-01–06/D-N07; igualdade canônica integral | run/1 imutável; privacidade; scorer aprovado; nenhuma comparabilidade automática | R-F04: APPROVED WITH DOCUMENTED LIMITATIONS; `3742fba`, `0afb6af`, `f68ecb7` | Relatório E-F04 §§6–19/23/27; cauda ranking/proveniência; fechado com limitações |
| E-F05 — originalmente integração | **Escopo posterior A1**, EF05-D01–05: predicado/controlador em memória; integração retirada do implementado | R1–R7; produtores intactos; not_assessed; sem T10 | R-F05: APPROVED WITH DOCUMENTED LIMITATIONS; `279b4b0`, `24abfcf`, `2ffb2d6`, `0be3f13` | Relatório E-F05 §§4/17/20/26; A1 fechado com limitações; integração formalmente adiada |
| E-F06 — originalmente versionamento | **S3**, EF06-S/EF06-G/D-N06-A/B/C: política e guardas; comparison/2 adiado | comparison/1 fechado; G10/D-N05; invariância estática dos produtores | R-F06: APPROVED WITH DOCUMENTED LIMITATIONS; `3080dfc`, `c8e111c`, `481ff7a` | Relatório E-F06 §§4/6–17/21–22; RV-01; S3 fechado com limitações |
| E-F03-C01/C02 — remediações intermediárias | B-01/M-01/L-01; C01 temporal reprovada, C02 incorpora eventos até decisão final | Sem fallback, sem atestação de host hostil ou emissão atômica | R-F03-C01: CHANGES REQUIRED; R-F03-C02: fechamento aprovado; `a3ca2e6`, `b77ce5d` contêm o delta acumulado | Relatório E-F03 §§34–35; sem commit independente inventado para C01; C02 fechada com limitações |
| E-F04-C01/C02 — qualidade pós-revisão | F-1/2 controles, F-4 guarda; F-3/C01-R1 esclarecido na C02 exclusivamente documental | ND-05 exato, produtores finitos e população completa | R-F04-C01: CHANGES REQUIRED documental; R-F04-C02: APPROVED WITH DOCUMENTED LIMITATIONS, C01+C02 CLOSED; `8ee2ec0`, `483f206`, `6b86603` | Relatório E-F04 §31 e §27; truncamento coerente pode ser aceito; fechado com limitações |
| E-F05-C01 — F-01/F-02 | Corrige relato/carga e classificação do cleanup; preserva resultado conservador | A1, predicado, comparação e E-F06 | R-F05-C01: APPROVED WITH DOCUMENTED LIMITATIONS; `6e8340c`, `bcffa55` | Relatório E-F05 §§26–27; N-01 informativo residual; fechado com limitações |
| E-F08 — consolidação | Só decisões, reconciliação, findings e relatório; briefing atual | Todos os contratos públicos/operacionais preservados | Nenhum commit; revisão independente ainda pendente | Este relatório e PHASE_E §24; encerramento documental proposto |

Não se confunde C.1/C.2 e D.1/D.2 com as remediações C01/C02 H4. Os commits acumulados mostram o delta; não são por si prova de aprovação de cada etapa. AUD-01 é tratado pela reconciliação das revisões externas, preservando os relatos pré-revisão.

## 6. Contratos preservados e alcance

| Camada | Contrato vigente e restrições |
|---|---|
| A | Corpus/dataset aprovados tecnicamente, validação de bytes/digests/identidades/evidências e spans; aprovação técnica não aprova integralmente ground truth humano. D-25 proíbe adversarial como evidência positiva; supporting não aumenta denominador required. |
| B | Hit@5, Required/Full-coverage@ctx por grupos, MRR@20, selection loss em contagem e doc-precision; groundedness literal/determinístico não é suporte semântico universal. Answerability conserva distinção entre literal, resposta substantiva e evidência de geração. Estados computed/not_applicable/inconclusive/human_review_pending e invalid_input não viram zeros ou aprovação. |
| C | Runner/captura Django e run/1, isolamento institucional e banco técnico dedicado, orçamento explícito D-21, controles D-22, retries/atomicidade. Processo de scoring H4 não atesta captura nem altera as regras operacionais. |
| D | comparison/1 fechado. D-17 usa fonte por documento, não só corpus_digest; fonte diferente é INVALID, texto processado divergente exige atestação individual para LIMITED, ainda adiado. D-18 requer runs independentes; retries/cópias não são repetições; geração/prompt/end_to_end requerem 3+3 e elegibilidade; retrieval/contexto podem usar 1+1 sob demais gates. D-19: diferenças não confirmam regressão; severidade/adjudicação humanas, candidatos T10 sujeitos às restrições históricas. G10 permanece restritivo. |
| H4 | Fronteira do scorer puro e processo separado, identidade do núcleo, reavaliação offline exata com produtores finitos, uniformidade A1 e guardas S3. Uniformidade não promove comparação; not_assessed permanece. Nenhum contrato novo de comparabilidade foi autorizado. |

A inspeção local mostrou diff vazio de `ff07f4b` a `bcffa55` para runner, reporting e os três arquivos `comparison*.py`. O delta E-F08 é somente dois Markdown. Isso verifica preservação de arquivos; não cria autorização para novas aplicações dos contratos nem substitui as revisões históricas.

## 7. T03 — findings e disposição rastreável

IDs são qualificados por origem para evitar colisão com F-01/N-01 de outras fases. Severidade e estado abaixo vêm das fontes citadas; a E-F08 não reclassifica LOW/INFO como bloqueante e não corrige código.

| Finding / origem | Severidade | Causa e estado | Evidência / remediação | Limitação residual |
|---|---|---|---|---|
| E-F05 F-01 | LOW | Relato pré-revisão e atribuição indevida de host ocioso; **resolvido** | R-F05/R-F05-C01 §8/16; E-F05 §§17/26; `bcffa55` | Falhas históricas continuam failed; fragilidade de tempo não foi corrigida |
| E-F05 F-02 | LOW | Cleanup preservava ineligible=True e perdia snapshot_failed com todos inelegíveis; **resolvido** | R-F05-C01 §§4–7/16; `6e8340c` | Continua conservador; diagnóstico acumulado limitado por N-01 |
| E-F05-C01 N-01 | INFO, não bloqueante | Cleanup sobrescreve erros anteriores por snapshot_failed; C01 também elimina run_ineligible em caso misto; **informativo, aberto/deliberado** | R-F05-C01 §6/D e §15; E-F05 §27, “Escopo, causa e solução”, tem redação mais ampla sobre precedência | Status not_established, nunca positivo; acumular motivos exigiria outro escopo. A nota atual explicita a diferença sem reescrever §27 |
| E-F06 RV-01 | LOW, não bloqueante | Guarda estática não cobre ready()→signals.py nem manage.py; **aprovado com limitação, documentado aqui** | R-F06 §§7/20; relatório E-F06 §§7/21.2/21.4 | Mudança nesses arquivos pode passar guard_sources. Eram idênticos nos três produtores; não é atestação do SUT, nem guarda operacional/CI universal |
| Timeout legado E-F02 openai | LOW na R-GERAL; preexistente | Import instrumentado excede 30 s sob carga; **aprovado com limitação, sem correção comprovada** | R-F05 §§11–13; E-F05 §§17/26; E-F06 §18 | Passes sem carga elevada e timeout sob sobrecarga em candidata/base; medir margem antes de CI/baseline, sem afrouxar controle nesta E-F08 |
| AUD-01 / R-GERAL §D | LOW | Status finais versionados antecedem aprovações externas; **reconciliado documentalmente nesta proposta, revisão E-F08 pendente** | Registro §2.1 e matriz §5; PHASE_E §24 | Transcrições completas não versionadas; nenhum relatório antigo é reescrito para parecer contemporâneo à aprovação |
| AUD-02 / R-GERAL §D | LOW | packaging não declarado; lxml/typing-extensions sem pin; **aberto, obrigação antes de baseline segundo auditoria/D-N04** | requirements.txt/requirements-dev.txt; scorer_identity.external_dependencies | Falha fechada UNVERIFIED sem packaging; fingerprint depende do ambiente. Nenhuma dependência alterada |
| AUD-03 / R-GERAL §D | LOW | Validação H4 concentrada em Windows; pytest padrão coleta suítes longas; **aberto** | Relatórios E-F03/05/06 e R-GERAL | Sem garantia de portabilidade/CI; marker é sugestão opcional, não implementada |
| AUD-04 / R-GERAL §D | Processo (sem severidade técnica numérica) | Registro/testes dependem de SHAs fora da main; **obrigação de integração futura preservada** | reevaluation.PRODUCERS; objetos `44881d0`, `ff07f4b`, `b77ce5d` | Auditoria recomenda merge commit, sem squash/rebase, para manter objetos alcançáveis. E-F08 não faz merge/PR; revisão futura deve preservar esses objetos |
| AUD-05 / R-GERAL §D | INFO | Regras extras .gitignore só no delta rejeitado; **informativo/aberto** | R-GERAL; reporting.ReportWriter e comparison_io.write_comparison recusam raiz do repo | Defesa adicional opcional não implementada; privacidade ainda exige PD-10/revisão, sem copiar delta rejeitado |
| E-F05 F-03/F-04 | INFO | F-03: predicado puro aceita evidência forjada autoconsistente sem entrada correspondente no controlador; F-04: margem do controle legado; **informativos, sem correção nesta entrega** | R-F05 §19 | O controlador aprovado não recebe esse tipo de entrada; uso direto do predicado não é atestação. Timeout é rastreado separadamente acima |
| E-F06 RV-02/RV-03 | INFORMATIONAL | Meta-controles do helper e natureza de desenvolvimento das guardas; **documentados** | R-F06 §20 | Não são mutações de produção nem validação operacional universal |
| E-F03 B-01/C01-H01 | HIGH históricos | Troca de __code__ e leitura temporal obsoleta de eventos; **resolvidos no modelo aprovado** | R-F03-C01 reprovou janela; R-F03-C02 §§4–18/21 e relatório E-F03 §§34–35; `a3ca2e6` | C01 reconstituída na contraprova independente, não snapshot exato; cauda final não atômica permanece M-01 |
| E-F03 M-01/L-01 | MEDIUM/LOW respectivamente na revisão original | M-01: observador no mesmo processo, **limitação documentada**; L-01: perda de evidência, **resolvida conservadoramente** | R-F03-C02 §§10–13/21; relatório §§29/34–35 | Falha auxiliar pode conservar evaluation UNVERIFIED; falha obrigatória retorna identity_failed. Não há atestação contra host hostil |
| E-F03 I-01 | LOW / INFORMATIONAL | Import após runtime() durante encode fora da janela do inventário; **aprovado com limitação** | R-F03-C02 §20; PHASE_E_F03 §6/35 | Não detecta universalmente import na emissão; nenhum caminho suportado o exerceu no probe legítimo. Não corrigido nesta entrega |
| E-F04 F-1/2/4 e F-3/C01-R1 | LOW; C01-R1 bloqueante documental sem nova severidade inventada | Controles de produtor/equivalência/população remediados; texto de truncamento corrigido na C02; **resolvidos nos limites documentados** | R-F04-C01/C02; E-F04 §31; `8ee2ec0`, `483f206`, `6b86603` | Flag false e truncamento coerente podem passar; cauda além top_k sem garantia estrutural; INFO-1/2 R-F04-C02 §11 permanecem informativos |
| Retenção E-F04 | LOW na R-GERAL | Writer mantém relatório privado no temp do SO; **pendente PD-10 definitivo** | E-F04 §9/21; E-F05 §27, “Preservação e limitações”; R-F05-C01 §14 | Codex removeu 18 diretórios de sua C01; revisão independente informou outros 18 criados e remoção não realizada. Não foi auditada a existência atual; E-F08 não fez limpeza |
| Identidade scorer/SUT, proveniência/host/dependências/provider | Limitações estruturais, sem severidade nova | **Aceitas limitadamente por D-N09 para preparação técnica**, não resolvidas | §§4.1/10; relatórios E-F03/04/05/06 | Não há atestação universal, comparabilidade positiva cross-commit ou validade empírica |
| Ausência de validação empírica/humana | Obrigação futura, sem severidade nova | **Formalmente adiada onde definido; demais decisões pendentes** | Briefing E-F08; R-GERAL §§F/H; §11 | Sem baseline, produção, generalização ou dispensa de revisão humana |

A afirmação de que nenhum HIGH/MEDIUM está aberto é da R-GERAL após remediações. M-01 não é eliminado: é limite de confiança documentado. D-N09 permite propor o fechamento técnico apesar dele; não o converte em defesa contra host hostil.

## 8. Evidências históricas de testes e revisões

**Nenhum teste funcional foi executado na E-F08.** Números abaixo são por rodada, sem soma transversal. As execuções Codex históricas estão nos relatórios; as independentes nas revisões externas. Ambiente recorrente H4: CPython 3.13.15 Windows, pytest 9.1.1, venv existente chamado via WSL; E-F05/06 registram Django 6.1.2. Resultados offline não são evidência de provider pago. Contagens de subconjuntos e retries não são testes únicos adicionais.

| Fase / fonte | Execução histórica Codex | Execução independente histórica / limite |
|---|---|---|
| A / span §17; R-A §11 | 190 passed/6 failed antes; 239 passed depois; combinada 526 passed/6 deselected; 10 falhas esperadas por modo de mutação | 239 passed; 526 passed/6 deselected. Não revisa integralmente ground truth humano |
| B / relatório §19; R-B §§12–15 | Final offline 691 passed/6 deselected; suíte global interrompida com 1 error de setup por vector indisponível, 1 deselected | B 133 passed; A+B 372; offline 691/6 deselected; bloqueio global preservado, sem passe PostgreSQL |
| C/C.2 / C.2 §§16/19–20; R-C2 §§12/15/20 | 39 PG C.2 passed (122,31 s), depois 39 (88,86 s); conjunta 955 passed sem skips. Desenvolvimento teve import Chunk ausente após 31 passes e ajuste de harness/mutação | PostgreSQL 18.6/pgvector 0.8.7 descartável: 955 passed, sem skips; inclui 39 C.2/9 C.1/17 C. PG. Probes reviewer: 15 passed e 1 erro de teardown próprio; offline 24 passed. Suíte backend completa não aprovada por isso |
| D/D.1/D.2 / D.2 §22; R-D §§5/7 | Antes: D/D.1 182 passed; primeiras D.2 10 passed/28 failed esperadas; final 668 passed; offline A–D 1.137 passed; 27 mutações passaram | 668 passed e 1.137 passed (inclui 668); 27 mutações Codex; 10/11 mutantes extras mortos e 1 equivalente sobrevivente. Sem suíte global/PG |
| E-F02 / relatório §§8/16–24; R-F02 §§9/14–16/19 | 87 funcionais em execuções identificadas, 12/12 classes mutantes; golden 32 IDs: 29 evaluations iguais e 3 rejeições iguais; A–D 1.137 passed | 87 passed + 12 mutações; 1.137 offline; 65 PG não executados. R-F02: 32 IDs eram 25 inputs distintos; X9 catálogo sobreviveu, motivando controle posterior E-F03. Não se chama isso 32 entradas únicas |
| E-F03 / relatório §35.3; R-F03-C02 §16 | C02: 105 passed (90 funcionais +15 mutações), E-F02 99 passed; A–D 1.137 passed; contraprova C01 8 falhas esperadas | 105 passed (514 s), E-F02 99 (839 s), A–D 1.137 (72 s); 38 focais sobrepõem 105. Golden/X9 e B-01/L-01 reexecutados; 6 mutantes extras mortos; PG/full backend não executados |
| E-F04 / relatório §§10/23; R-F04 | Golden persistido do runner histórico ff07f4b sobre fakes, dev36 exato; final 116 passed/1 skipped; regressão inicial 1.329 passed/12 errors de setup E-F02 aos 180 s; repetição 12 mutações passed | R-F04 §16: 116 passed/1 skipped (706 s); A–D/E-F02/E-F03 funcionais 1.314 passed (1.174 s). Não promove equivalência sintética a captura real; falhas/retries do §23 permanecem históricos |
| E-F04-C01/C02 / §31.15; R-F04-C01/C02 | V3 131 passed/1 skipped; V4 14/14 mutantes originais detectados (15 passed/3 deselected); V2 3/3 novos; golden dedicado 36/36, 1 passed; V6 1.314 passed; exploração 9 passed/3 failed/102 deselected | C01 verificou resultados independentemente mas reprovou redação; C02 aprovou por leitura/hashes e **não executou testes**. A4 preserva condição da flag; skip H1 Windows por symlink sem privilégio não é passe |
| E-F05 / relatório §17/26; R-F05 | V3 final 108 passed (11/11 mutações); consolidada histórica 1.574 passed/1 failed/1 skipped, inclui 103 E-F05 intermediários; falha timeout preservada | R-F05 §§14–16: 108 E-F05 passed, 27 probes passed, 9 mutantes mortos/2 equivalentes sobreviventes; E-F02+03 204 passed sem carga elevada; E-F04 131 passed/1 skipped; A–D não reexecutadas nessa revisão. Não se recalcula total artificial nem se declara consolidada verde |
| E-F05-C01 / relatório §27, “Evidência de regressão e validação” / “Arquivos alterados e estado final”; R-F05-C01 §10 | Focais 16 passed (inclui controle herdado); E-F05+C01 123 passed (933,50 s); E-F06 101 passed (58,36 s); rodada vermelha pré-correção preservada | C01 15 passed (subconjunto), E-F05+C01 123 passed (426 s), E-F06 101 passed (22,9 s). Probes do reviewer 11 passed/2 failed por expectativas próprias; sem defeito de produto nessas duas falhas; sem A–D/E-F02/03/04 completas |
| E-F06 / relatório §§14–18; R-F06 §§14–16 | 101 passed e 668 D/D.1/D.2 passed; 8/8 M06 detectados, 3 controles de imports H4; desenvolvimento parou em pin placeholder (16 passes) e encoding Git (27), depois corrigidos | 101 passed (25,4 s), D 668 (13,5 s), 22 probes passed, 6/6 mutantes extras. M06-02/03 são meta-controles do helper. Camada 3 e timeout E-F02 não executados |
| Auditoria geral / R-GERAL introdução/§F | Não aplicável | **Nenhum teste executado**; Git/leitura/hashes. Evidência de auditoria não é nova rodada verde |
| E-F08 / esta entrega | Somente validações documentais V1–V6 (§13) | **Revisão independente ainda pendente** |

R-F04 §17 registrou X2, X5b e X5c sobreviventes antes da C01; os controles C01 passaram a detectá-los. R-F04-C01 §§11–13 registra probes próprios: 25/26 passaram na primeira rodada, uma falha de seleção da fixture corrigida; segunda rodada 5 passed/2 skipped por fixtures sem float adequado. Esses skips não provam a propriedade. Os relatórios preservam as demais rodadas exploratórias e comandos, sem duplicação integral aqui. E-F04 §23 registra ainda 102 passed/3 failed/1 skipped, 75 passed/1 failed/1 skipped, M04 9 passed/1 failed e rodadas interrompidas; não são passes adicionais nem foram apagadas. E-F05 C01 §27, “Evidência de regressão e validação”, registra a contraprova vermelha, e sua aprovação não apaga essa sensibilidade à regressão.

### 8.1. Timeout legado E-F02

E-F05 §17/26 e R-F05 distinguem carga de execução isolada. Permanecem failed: consolidada e repetições Codex de 48,23 s, base 47,30 s e final 78,33 s. O log chamado idle sobrepôs-se ao check Django e não prova host ocioso. A revisão obteve passes sem carga elevada e timeout sob forte carga em candidata e base. Probe descartável com 300 s terminou em cerca de 66 s com operational_boundary_violated; não é o teste oficial de 30 s nem correção dele. Não se ampliou timeout ou alterou teste nesta E-F08.

## 9. Obrigações adiadas e acompanhamento

| Obrigação | Situação / mecanismo | Condição antes de conclusão dependente |
|---|---|---|
| Juiz LLM opcional | Formalmente adiado, governança técnica do backlog | Escopo/autorização próprios; evidência e calibração adequadas |
| Canários reais/pagos | Formalmente adiados | Autorização de execução/orçamento/provider; fakes não bastam |
| Calibração humana/empírica | Formalmente adiada, obrigatória onde necessária | Revisão de ground truth, métricas e decisões bloqueantes segundo contratos aplicáveis |
| Integração H4/T09/T10 | Formalmente adiada; governança técnica do backlog Clarus acompanha; sem feature autorizada | Escopo e aprovação arquitetural próprios, consumidores e contrato versionado para nova semântica |
| comparison/2 | Adiado D-N06-B | Nenhum desenho/contrato futuro pré-aprovado |
| LIMITED / atestação de âncoras | Adiado E-D02 | Prova individual e autorização própria; reavaliação H4 não desbloqueia |
| Holdout | Restrito E-D08, sem autorização nesta entrega | Autorização própria; preservar 5/4/3, sem tuning ou inferência indevida |
| E-F00 / E-F07 | Não autorizada / opcional, respectivamente | Nenhuma obrigação de implementação criada pela E-F08; D-N10 decidirá pacote pré-baseline |

Não há cronograma ou responsável individual inventado. A governança acompanha a integração; esta documentação não cria feature executável ou contrato novo.

## 10. D-N09 — limites metodológicos, operacionais e de proveniência

Para cada linha, D-N09 aceita somente o risco de encerrar a **preparação técnica**; os adiamentos do §4.2/4.3 complementam a decisão quando indicados. Obrigações abaixo não são anuladas.

| Limitação | Demonstrável pelas evidências delimitadas | Não demonstrável / alcance proibido | Decisão de fechamento e obrigação futura |
|---|---|---|---|
| Scorer e observador | Processo isolado, origens/bytes/Git/ambiente e eventos até janelas E-F03; remediações conservadoras | Atestação universal do interpretador/host, código nativo/finalizers, observador hostil ou cauda atômica até write; imports tardios I-01 fora da janela | D-N09 limitada; nova fronteira de confiança se necessário em operação; I-01/M-01 continuam documentados |
| SUT/captura Django | Invariância estática do caminho de captura delimitado: inventário de 41 fontes por produtor, 40 pins idênticos e duas versões autorizadas do comando misto evaluate_rag; conjunto finito de três produtores; guardas de desenvolvimento | Execução histórica efetiva, Django inteiro/dinâmico, DB/estado em memória, manage.py/ready/signals fora da guarda, versões arbitrárias RAG | D-N09 + adiamento integração; futura arquitetura/evidência para comparabilidade e atestação, sem relaxar G10 |
| Proveniência run/1 | Consistência de bytes/digests, objeto Git disponível, corroboração finita de artefatos externos; reavaliação exata quando elegível | run/1 não é assinatura; commit/dirty/digests não autenticam produtor histórico. Equivalência de métricas não elimina captura incorreta | D-N09; futura política/evidência de autenticidade quando necessária. Nenhuma atestação histórica concedida |
| Ambiente/extração | Ambiente Windows exercitado, versões/RECORD e dependências observadas; falha fechada se evidência insuficiente | Portabilidade universal/cross-host, todas dependências nativas, estabilidade futura de extração/provider | D-N09; AUD-02 antes de baseline e validação na plataforma-alvo; não instalar/pinar nesta entrega |
| Dados/ground truth | Corpus sintético, validação estrutural, evidências/grupos/âncoras e D-25 | Representatividade institucional, completude semântica e revisão humana integral | D-N09 + adiamento calibração; revisão humana e validação empírica antes de conclusões dependentes |
| Holdout/LIMITED | Split 36/12 preservado; dos 12: 5 compartilham required com dev, 4 têm required sem compartilhamento, 3 sem required | Generalização/independência semântica, sete required inéditos, LIMITED positivo sem atestação individual | D-N09; E-D08/E-D02 preservadas; autorização e estratificação próprias, sem tuning |
| Reavaliação/ranking | ND-05 exato; casos suficientes validados, flag true detecta inconsistência abaixo top_k | Completude universal da cauda; flag false/truncamento coerente podem passar; igualdade não é causalidade | D-N09; limitações R-F04-C02 permanecem; escopo futuro se garantia maior for necessária |
| Retenção/privacidade | Writers privados e restritivos; relatórios históricos/derivados podem ser sensíveis; núcleo PD-10 vigente | Autorização de publicação ou política definitiva, eliminação automática de relatórios temp | D-N09 limitada; PD-10 definitivo e revisão/sanitização antes de compartilhar; estado atual dos diretórios não auditado |
| Provider/operação | Guardas offline e testes determinísticos/fakes/golden; controles operacionais existentes | Determinismo externo, smoke pago/canários reais, baselines reais aprovadas e critérios completos ratificados de produção | D-N09 + adiamentos; evidência empírica/humana, decisões D-N10/PD-09/PD-10 e autorização institucional quando aplicável |

## 11. Pendências por finalidade

**Validação empírica e revisão humana:** não executadas nem dispensadas. Permanecem ground truth, representatividade, calibração, métricas não determinísticas, interpretação de diferenças e adjudicação de candidatos T10. Baselines e conclusões dependentes de provider exigem evidência própria. Os canários só exercitados sinteticamente não demonstram comportamento real do modelo.

**Baseline/produto:** D-N10 decide o pacote obrigatório pré-baseline; PD-09 define autoridade/processo/aprovação formal. Ambas pendentes. A auditoria R-GERAL §H também requer política definitiva PD-10, tratamento ambiental AUD-02/D-N04, margem do timeout, plataforma-alvo e revisão humana/política de holdout antes de baseline. São obrigações apontadas, sem nova decisão técnica implícita ou feature autorizada.

**Publicação/retenção:** PD-10 restritivo segue em vigor para runs e derivados. Sanitização e revisão são necessárias; nenhum arquivo operacional privado foi incorporado. Retenção, compartilhamento e publicação definitivos continuam pendentes; a E-F08 não estabelece política nem faz limpeza.

**Produção/instituição:** inexistem critérios completos ratificados ou autorização de operação por esta entrega. As limitações de captura/SUT/provider e host controlado exigirão evidências e decisões próprias conforme o uso. R-GERAL §H registra requisitos adicionais para produção; D-N09 não aceita esses riscos por autoridade institucional externa nem autoriza operação. Também não autoriza automaticamente nova comparação entre commits.

## 12. Git e prontidão documental para PR

### 12.1. Base, criação e inventário

Git WSL `/usr/bin/git`, 2.43.0. Origem `clarus-bk020-e-f05-c01`, branch `fix/bk-020-e-f05-c01`, HEAD `bcffa557bf44846fe1b06d9b837d332f85f256b5`, working tree limpa/staging vazio. Foram conferidos inventário porcelain, status/diffs/untracked, branch/HEAD/log, commit existente, branch/caminho E-F08 disponíveis (inclusive ausência de symlink), vínculos gitdir/commondir dos seis worktrees e locks. Apenas lock protetivo E-F01, sem lock transacional encontrado; nada removido.

Comando executado na origem:

```bash
git worktree add -b feat/bk-020-e-f08-technical-closure ../clarus-bk020-e-f08 bcffa55
```

Novo worktree inicialmente limpo, branch exclusiva e HEAD-base confirmado. Apenas este relatório foi criado e PHASE_E recebeu nota posterior §24; bytes anteriores da PHASE_E foram preservados integralmente. Nenhum conteúdo rejeitado foi copiado.

| Worktree anterior | Branch preservada | HEAD preservado | Working tree / staging |
|---|---|---|---|
| Clarus | feat/bk-020-ai-evaluation | ff07f4b270c0254d44f657cd40268d360167ebd8 | 7 modificados +7 untracked; vazio |
| clarus-bk020-e-f01 | feat/bk-020-e-f01-evaluator-boundary | b77ce5d86525e84bf30841b7a3eb6ace68bdd048 | Limpo; vazio; lock protetivo preservado |
| clarus-bk020-e-f04 | feat/bk-020-e-f04-offline-reevaluation | 6b86603fc7e6ab1786535ca6a882cfc5503fec2a | Limpo; vazio |
| clarus-bk020-e-f05 | feat/bk-020-e-f05-evaluator-uniformity | 0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d | Limpo; vazio |
| clarus-bk020-e-f05-c01 | fix/bk-020-e-f05-c01 | bcffa557bf44846fe1b06d9b837d332f85f256b5 | Limpo; vazio |
| clarus-bk020-e-f06 | feat/bk-020-e-f06-report-compatibility | 481ff7a90921d6910ee4b51cb317eaefe56dbbd2 | Limpo; vazio |

Preservação: snapshot inicial privado de inventário/status/staging e hashes dos 14 arquivos originais; comparação final independente da redação deste relatório. As leituras iniciais de status foram Git normais, podendo atualizar stat-cache; hashes binários dos seis índices foram capturados **depois dessas leituras e antes da criação**, não antes da primeira consulta. Leituras seguintes usam `--no-optional-locks`; comparação final de índices vale a partir dessa captura. Nenhuma restauração administrativa foi feita para ocultar diferenças.

Lock E-F01: `BK-020 E-F02 managed with WSL Git; preserve cross-environment worktree metadata`, SHA-256 `5cc6ee931c8b3edbc6b6979d20ea468530a2233e36b125e34f3ac918496b3edb`. Os hashes atuais dos 14 arquivos também coincidem com PHASE_E §4; relatório original não foi editado.

### 12.2. Histórico local e limites da prontidão

`main` local existe em `5f4dcd3ff9a5fa72a0e8a3a28b1da4ea673d1d3b`, mesma referência descrita em R-GERAL. `git merge-base --is-ancestor main HEAD`: exit 0; `git rev-list --count main..HEAD`: **46**; `git log --merges --oneline main..HEAD`: vazio. HEAD E-F08 permanece na base; portanto o delta documental ainda não integra essa contagem. Os HEADs aprovados e commits citados foram confirmados como ancestrais; nenhum commit foi criado ou reescrito.

- **Prontidão histórica do código aprovado:** R-GERAL concedeu READY FOR PR WITH DOCUMENTED LIMITATIONS, condicionada à preservação do histórico/objetos (AUD-04). Seu parecer de encerramento completo ainda era INCOMPLETE por decisões e documentação então ausentes.
- **Prontidão documental proposta após E-F08:** decisões posteriores registradas e evidências reconciliadas; pronta para revisão independente, sem conclusão antecipada de aprovação.
- **Aprovação final:** pendente de Claude Code para o delta E-F08. A sugestão histórica da auditoria de estado futuro não substitui esta condição expressa do briefing atual.

Não houve fetch, pull, push, PR, merge, rebase, amend, reset, clean, GC/prune, remoção de lock, staging, commit ou alteração de identidade. Nenhuma verificação do estado atual do remoto foi feita; referências remotas locais, mesmo se existentes, não provam sincronização. AUD-04 deve acompanhar eventual PR, sem executar sua recomendação nesta E-F08.

## 13. Validação proporcional E-F08

| Validação | Resultado efetivamente conferido nesta E-F08 |
|---|---|
| V1 — referências | 23 ocorrências de links locais, 22 destinos distintos existentes nos dois documentos; 48 referências por SHA resolvidas em objetos commit locais e conferidas como ancestrais de HEAD (aliases curtos/completos não são commits adicionais). Seções citadas conferidas nos trechos relevantes; nenhuma referência a subseção inexistente mantida. As 16 referências externas por sessão/linha/bloco tiveram seus SHA-256 recalculados diretamente do texto assistant nas transcrições e coincidem com §2.1. Isso não autentica o conteúdo. |
| V2 — decisões | Conferência de briefing, PHASE_E §24 e §§4/9/11 deste relatório: D-N09 limitada; roteiro e integração adiados; E-F08 documental; D-N10, PD-09 e PD-10 definitivo continuam pendentes. |
| V3 — contratos | Inspeção do texto e diff: nenhum comparison/2 implementado/autorizado, G10 relaxado, H4/T10 integrado, comparabilidade positiva, baseline ou produção aprovadas. Somente documentação alterada. |
| V4 — consistência | Conteúdo anterior de PHASE_E preservado byte a byte como prefixo; somente §24 acrescentado. Estados históricos são reconciliados cronologicamente; nota posterior e relatório coincidem nas decisões, A1/S3 e revisão pendente. |
| V5 — diff | `git diff --check`: **exit 0**, stdout/stderr vazios. Relatório untracked inspecionado integralmente também por whitespace, fences, links e critérios; `git diff --no-index --check /dev/null backend/evaluation/PHASE_E_F08_REPORT.md`: **exit 1**, sem diagnóstico de whitespace, apenas aviso de conversão futura LF→CRLF. O retorno da comparação do arquivo novo não é falha de teste. UTF-8/newline final presentes, sem espaços finais ou conflitos. |
| V6 — isolamento/preservação | Branch E-F08 correta e HEAD-base preservado; staging vazio; seis registros anteriores iguais em HEAD/branch/status, índices binários idênticos à captura anterior à criação, lock idêntico e 14 hashes originais iguais antes/depois e à tabela histórica PHASE_E §4. Sete worktrees no total. Nenhum commit, push ou PR. |

Estado final do delta: ` M backend/evaluation/PHASE_E.md` e `?? backend/evaluation/PHASE_E_F08_REPORT.md`; `git diff --name-status` mostra somente PHASE_E, `git diff --cached --name-status` vazio e lista untracked contém somente o novo relatório. Untracked não é coberto pelo diff comum; sua inspeção foi separada.

Testes funcionais A–D/E-F02/E-F03/E-F04/E-F05/E-F06, golden/mutações, PostgreSQL e checks Django/Ruff **não executados nesta entrega**: só documentação, nenhum defeito técnico novo que exigisse teste focal. As únicas verificações executadas são documentais/Git. Não se atribui nova aprovação às suítes históricas.

## 14. Critérios de aceite e tasks

| Task | Resultado da implementação documental | Aprovação independente |
|---|---|---|
| E-F08-T01 | Concluída: quatro decisões, limites e pendências §§4/9–11 | Pendente |
| E-F08-T02 | Concluída: A–D/H4/remediações e contratos §§3/5–6 | Pendente |
| E-F08-T03 | Concluída: findings/testes/limitações, incluindo fontes externas §§2/7–11 | Pendente |
| E-F08-T04 | Concluída: relatório, PHASE_E §24 e prontidão proposta §§12–15 | Pendente |

| Critério | Estado | Evidência |
|---|---|---|
| AC-EF08-01 — Worktree exclusivo da base | Atendido | §12.1 |
| AC-EF08-02 — Seis anteriores preservados | Atendido | §12.1; V6 |
| AC-EF08-03 — Original/14 arquivos preservados | Atendido | §12.1; V6 |
| AC-EF08-04 — Somente documentação | Atendido | V5 |
| AC-EF08-05 — D-N09 limitada | Atendido | §4.1 |
| AC-EF08-06 — Sem autorização institucional/operacional | Atendido | §4.1/11 |
| AC-EF08-07 — Juiz LLM adiado | Atendido | §4.2 |
| AC-EF08-08 — Canários reais/pagos adiados | Atendido | §4.2 |
| AC-EF08-09 — Calibração adiada sem dispensa | Atendido | §4.2 |
| AC-EF08-10 — Integração não implementada | Atendido | §4.3 |
| AC-EF08-11 — Sem feature futura autorizada | Atendido | §4.3 |
| AC-EF08-12 — Governança do backlog | Atendido | §4.3/9 |
| AC-EF08-13 — comparison/1, G10 e not_assessed | Atendido | §4.3/6 |
| AC-EF08-14 — D-N10/PD-09/PD-10 pendentes | Atendido | §4.4/11 |
| AC-EF08-15 — A–D reconciliadas | Atendido | §5; R-A/B/C2/D |
| AC-EF08-16 — E-F01–06 reconciliadas | Atendido | §5; registro §2.1 |
| AC-EF08-17 — C01/C02 existentes | Atendido | §5/7 |
| AC-EF08-18 — E-F05-C01 e limites | Atendido | §5/7; R-F05-C01 |
| AC-EF08-19 — Findings obrigatórios rastreados | Atendido | §7; R-GERAL |
| AC-EF08-20 — Falhas/skips históricos preservados | Atendido | §8/8.1 |
| AC-EF08-21 — Identidade/proveniência limitadas | Atendido | §10 |
| AC-EF08-22 — Holdout/LIMITED restritos | Atendido | §9/10 |
| AC-EF08-23 — Sem validação empírica | Atendido | §10/11 |
| AC-EF08-24 — Retenção sem política nova | Atendido | §7/10/11 |
| AC-EF08-25 — Fontes externas distintas de autorização | Atendido | §2/2.1 |
| AC-EF08-26 — Relatório criado | Atendido | Este arquivo |
| AC-EF08-27 — PHASE_E focal, histórico preservado | Atendido | PHASE_E §24; V4 |
| AC-EF08-28 — Referências/links validados | Atendido | V1 |
| AC-EF08-29 — diff --check sem problemas novos | Atendido | V5 |
| AC-EF08-30 — Nenhum código/contrato alterado | Atendido | V3/V5 |
| AC-EF08-31 — Sem passe atribuído a suíte omitida | Atendido | §8/13 |
| AC-EF08-32 — Prontidão histórica/proposta distintas | Atendido | §12.2 |
| AC-EF08-33 — Sem aprovação prematura | Atendido | §1/15 |
| AC-EF08-34 — Sem staging/commit/push/merge/PR | Atendido | §12/13 |

“Atendido” significa a exigência da implementação documental foi conferida; não aprovação independente da E-F08. Nenhum AC exige que este agente antecipe a revisão final. O estado de aprovação independente permanece pendente.

## 15. Conclusão proposta e revisão independente pendente

A–D, E-F01–E-F06 nos escopos aprovados A1/S3 e remediações identificadas possuem vereditos históricos favoráveis com limitações rastreadas. As quatro decisões formais atuais permitem propor o encerramento do **escopo de preparação técnica implementado**, preservando obrigações adiadas e pendências humanas, empíricas, de produto e institucionais.

**A E-F08 permanece pendente de revisão independente do Claude Code.** O estado `APPROVED SCOPE CLOSED WITH DEFERRED OBLIGATIONS` é pretendido e condicionado a essa aprovação; **não é declarado alcançado**. Até lá: **Encerramento documental proposto — aprovação independente pendente**. Nenhuma baseline, publicação, produção, comparabilidade positiva H4 ou atestação histórica foi autorizada.
