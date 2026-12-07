# BK-023 — Registro de encerramento

**BK-023 — ACCEPTED WITH DOCUMENTED LIMITATIONS**

| Campo | Valor |
|---|---|
| Data da decisão | 06/12/2026 |
| Decisões | **BK-023 D-20** (aceitação funcional e separação da qualificação operacional) e **BK-023 D-21** (postergação da CI hospedada para o PR), aditivo à D-14 |
| Aprovação | Expressa, da coordenação do Clarus, comunicada na sessão de formalização de 06/12/2026. Não existe ata ou assinatura arquivada além deste registro |
| HEAD de referência da aceitação | `d910b85b514def31f5fed442f5e74ad2c798abda` (branch `feat/bk-023-systemic-tests`) |
| Inventário de fontes de referência | 535 fontes, SHA canônico `f5071a6cb35c481baf807f6601ee4e7157e8638c49bf4069a700d44bd05bd80c` (JSON ordenado e compacto de caminho→SHA-256) |
| Parecer independente | [auditoria de encerramento no `d910b85`](bk-023-evidence/closure/independent-closure-audit-d910b85.md): `BK-023 — FUNCTIONALLY ACCEPTABLE, FORMAL CLOSURE PENDING` |
| Pendências transferidas | [registro de pendências operacionais](bk-023-operational-pendencies.md) OP-01 a OP-04 |

A aceitação é **funcional e sistêmica**. Ela não certifica o laboratório de testes (D-12) nem a execução global formal (R5), e não autoriza produção nem integração.

O commit que adiciona este registro produz um HEAD documental novo. Esse HEAD difere do `d910b85` apenas por arquivos em `docs/`. Fontes de produção, testes e infraestrutura continuam idênticos ao HEAD de referência, e é só a ele que a aceitação se aplica.

## 1. Identificadores das decisões

Os identificadores propostos pela coordenação (D-15 e D-16) já estavam em uso no BK-023:

- **D-15** é a base Git do worktree dedicado (tabela de decisões da pré-análise; relatório P1).
- **D-16** é o limite de socket do transporte Redis (commit `aafb919`; relatório de remediação P2).
- **D-17 a D-19** também estão atribuídas (remediação P2).

Foram adotados os primeiros identificadores livres no BK-023. Os números D-2x aparecem no repositório apenas em `backend/evaluation`, com significado próprio da BK-020; por isso, esses identificadores devem ser citados sempre com o prefixo BK-023.

| Proposto | Definitivo | Conteúdo |
|---|---|---|
| D-15 | **BK-023 D-20** | Encerramento funcional com limitações documentadas; D-12 e R5 transferidas para pendências operacionais independentes, sem serem consideradas cumpridas |
| D-16 | **BK-023 D-21** | G-D14-14 adiado para o PR; o workflow `bk023-systemic.yml` deve ser executado e aprovado antes da integração |

## 2. Base documental e limitação do texto primário da D-14

O texto primário da D-14 e o contrato integral dos gates G-D14-xx **não estão arquivados** no repositório nem nas raízes privadas inspecionadas. A D-14 é conhecida apenas pelos relatórios que a aplicaram:

- [`bk-023-p4-remediation-report.md`](bk-023-p4-remediation-report.md) §1 registra que a D-14 aprovou o plano de remediação e "critérios condicionais de encerramento", sem conceder aceite imediato da P4.
- O mesmo relatório, §20, registra que G-D14-14 depende de publicação e de execução hospedada das duas workflows, e que G-D14-15 depende da "revisão final independente do Claude Code". Ele também registra que "o gate de R5 verde não foi cumprido".
- Os gates G-D14-01 (B1) e G-D14-02 (B2) aparecem nos JSON de gate em `bk-023-evidence/p4-d14/`.
- A pré-análise ([`bk-023-pre-analise-tecnica-original.md`](bk-023-pre-analise-tecnica-original.md)) traz, em §18, a política "encerramento → + R5". Em §31, o AC-23 diz "Revisão independente no SHA final; R5 sem nova falha", sob o rótulo "propostos, não aprovados".

Este aditivo se fundamenta nesses relatórios, no parecer independente e na decisão expressa da coordenação. A decisão histórica não foi reescrita. Os documentos e índices D-14 existentes permanecem byte a byte. Se o texto primário da D-14 contiver uma exigência que este aditivo não alcança, essa exigência prevalece e deve ser tratada como pendência; ver §7.

## 3. Aceitação das tasks T01–T11

As execuções verdes de R2, R3 e R4 pertencem à candidata LF de 533 fontes, em `bk-023-evidence/p4-d14/lf-final/` (Windows, Python 3.13.15, PostgreSQL 18.6/pgvector 0.8.7, Redis, Chrome/CDP). O delta dessa candidata para o `d910b85` tem 12 arquivos:

- dois arquivos de produção em `apps/documents/evaluation/` (portabilidade do scorer BK-020);
- o harness da R5, que só se ativa nos perfis `R5`/`r5-f07`;
- um teste novo de portabilidade;
- o pin `lxml` em `requirements.txt`.

Nenhum desses arquivos fica no caminho dos fluxos sistêmicos. Pela análise estática do parecer, a evidência de R3/R4 continua aplicável. **R3/R4 não foram reexecutados no SHA exato** (limitação L-01).

| Task | Cenários | Evidência | Resultado | Limitações | Status |
|---|---|---|---|---|---|
| T01 upload → resposta | S-01, S-05, S-06 (pdf/docx), S-07 | `lf-final/r3-final-01`, `-02` e `-reverse` | 3× PASS; mutação M-P1-03 detectada | Provider fake; S-02 é eager e só diagnóstica | ACCEPTED WITH LIMITATIONS |
| T02 Widget | S-10 e smoke do Widget | `lf-final/r4-final-candidate` | PASS; mutações P3 detectadas | Só Chrome; HTTP loopback | ACCEPTED WITH LIMITATIONS |
| T03 tenant isolation | S-03 (chat, widget, integration), S-08, S-04, S-10 | R3 e R4 | PASS; M-P1-01, M-P1-02, M-P1-04 e M-P3-foreign-source detectadas | — | ACCEPTED |
| T04 página externa | S-11 (cross-site, CSP do host, frame-ancestors, offline via CDP) | R4 | PASS; M-P3-host-csp e M-P3-artificial-network detectadas | Sem TLS ou múltiplos hosts reais | ACCEPTED WITH LIMITATIONS |
| T05 contexto autenticado | S-12, S-13 | R3 | 3× PASS | — | ACCEPTED |
| T06 broker | S-20 a S-25 e C16 | R3; M-R-01 e M-R-02 | PASS | Timeouts por operação de I/O, não um prazo fim a fim (D-16) | ACCEPTED WITH LIMITATIONS |
| T07 provider de IA | S-30 a S-33 | R3 | PASS | Exceções reais do SDK openai, sem OpenAI real | ACCEPTED WITH LIMITATIONS |
| T08 retry e idempotência | S-40, S-41, S-42, S-44; S-43A/B com prefork Linux | R3; `p2-remediation/S43A.json` e `S43B.json`; M-R-03 | PASS | S-43 no harness da época do P2 (`27257be`), com visibility timeout de teste de 20 s | ACCEPTED WITH LIMITATIONS |
| T09 concorrência | S-04, S-16, S-17, S-18 | R3 | PASS | Barreiras determinísticas, sem carga | ACCEPTED WITH LIMITATIONS |
| T10 feedback e analytics | S-14, S-15; Feedback no Chrome em S-10; smokes Feedback 60/60 e Panel 59/59 | R3 e R4 | PASS | Ligação Feedback real → contagem Analytics distribuída (L-08) | ACCEPTED WITH LIMITATIONS |
| T11 regressão crítica | `run_systemic` R1–R4, `systemic_profiles.py`, `bk023-systemic.yml` | R1 até 313; R2 209; R3 3×47; R4 122; S-50 com 13/13 mutações | PASS localmente | CI hospedada pendente (OP-03); R5 formal pendente (OP-02) | ACCEPTED WITH LIMITATIONS |

**Regressão global.** A global diagnóstica Linux no `d910b85` não é uma R5. Resultado:

- 5.240 coletados, 5.179 selecionados;
- **5.111 passed, 0 failed, 0 errors**;
- 68 skipped, 61 deselected;
- EF02 `[openai]` em 6,535 s, com timeout de 30 s.

As duas falhas da R5 histórica (EF02 com timeout, EF06 por import) são testes da BK-020 e passam nessa execução. A evidência fica na raiz privada local `clarus-bk023/linux-global-diagnostic-postfix-20261206T050715Z/`, fora do repositório. Os SHA-256 de `SHA256SUMS`, conferido com sucesso em 06/12/2026, são:

- `SHA256SUMS`: `06e3b4721924ee3741a64f74814b6d31c984b8de9bf7c34d1c24a8e5a6ad90ad`
- `report.json`: `8330dd69af0513292253d6192b7562f6bdc7838e115572aa7734fa182dcbc612`
- `global/junit.xml`: `2241d4ba52dcbbcfdeb35e9daeb57fee9e718bc786f04e69487bcc23e4b6fcb5`

Essa global **não executa nenhum teste sistêmico**. A seleção `not integration` exclui os 56 testes do laboratório sistêmico e as 4 integrações Redis históricas, que são cobertos por R3/R4.

## 4. Cenário E2E essencial (Institution A / Institution B)

O teste único `backend/tests/test_systemic_browser.py::test_S10_widget_real_rag` comprova o cenário. Passou em `lf-final/r4-final-candidate`. O teste faz o seguinte:

1. Envia os documentos de A (A e A2) e de B pela API real. O worker Celery é externo e real, e a indexação usa PostgreSQL/pgvector.
2. Exige, como controle de potência, que o documento B vença o ranking sem escopo (`B_MUST_WIN_UNSCOPED`). Com `CLARUS_RAG_TOP_K=1`, qualquer vazamento devolveria B.
3. Faz a pergunta pelo Widget A no Chrome real, passando por loader, iframe e API.
4. Verifica que:
   - o retrieval capturado e as fontes persistidas estão contidos nos chunks do documento A;
   - as fontes são exatamente os chunks selecionados;
   - o input enviado ao SDK contém o marcador de A e nenhum marcador de A2 ou de B;
   - a resposta persistida é igual à exibida no DOM;
   - a conversa e a sessão do Widget pertencem à instituição e ao assistente de A.
5. Verifica que o Feedback fica vinculado à Message correta e que o acesso cruzado de B devolve 404 sem alterar estado.

A mutação `M-P3-foreign-source`, que injeta fontes de outra instituição, é detectada pelo teste, e o teste volta a passar quando o código é restaurado (`bk-023-evidence/p4/s50.json`). S-03 cobre o mesmo isolamento nos canais chat, widget e integration, e S-04 cobre A e B simultâneos.

**O provider é um fake determinístico do SDK** (só a classe `openai.OpenAI` é substituída). A prova é de que o contexto enviado e a resposta são restritos ao tenant autorizado. Ela não demonstra a qualidade de grounding de um modelo real, que está fora do escopo (pré-análise §33, item 50).

## 5. D-12 e R5 (BK-023 D-20)

- **R5 formal:** não houve execução completa com sucesso sob o contrato operacional. A última R5 formal (`p4-d14/resumption-final`) terminou vermelha: 5.102 passed, 2 failed. A tentativa seguinte foi recusada pelo gate ambiental (relatório D-14 final local). A global Linux de 06/12/2026 é **diagnóstica** e não substitui a R5.
- **D-12:** a qualificação do laboratório Linux (rootless Docker, watchdog systemd, N14, recibos B1/B2/B3) **não está concluída**. O piloto ficou bloqueado antes de selar recursos, e a D-12 não está qualificada integralmente.
- **Ambas continuam pendentes** como OP-01 e OP-02. Não são declaradas cumpridas.
- **Nenhum fluxo T01–T11 depende exclusivamente dessas garantias.** A seleção da R5 é `not integration` e não contém nenhum cenário sistêmico. O que só a R5 acrescenta é regressão global no laboratório formal: a propriedade C01 do F07 (BK-019), os 65 testes PostgreSQL especializados e HC (BK-020/021) e o vínculo com os recibos.
- **Efeito do aditivo.** A D-20 retira "R5 verde" das condições de encerramento do BK-023 estabelecidas pela D-14. O mesmo vale para a qualificação D-12 Linux, que só era pré-requisito dessa R5. As duas passam a ser qualificação operacional independente. O AC-23 da pré-análise, na parte "R5 sem nova falha", segue o mesmo tratamento.

A ausência dessas qualificações é **ausência de evidência e risco operacional não qualificado**, não defeito demonstrado do produto.

## 6. G-D14-14 — CI hospedada (BK-023 D-21)

**Status: NÃO EXECUTADO, NÃO APROVADO, ADIADO PARA O PR.**

- O workflow `.github/workflows/bk023-systemic.yml` roda R1 no push e R1/R2/R3 no pull request. Ele nunca foi executado em GitHub Actions. O workflow `bk022-contracts.yml` recebeu `--current bk023` e também não foi executado hospedado.
- **Antes da integração**, as duas workflows devem ser executadas no PR e aprovadas. Isso é condição para o merge, não para este encerramento funcional.
- **Falhas relevantes** devem ser investigadas. Se indicarem defeito em fluxo coberto por T01–T11, podem reabrir a aceitação das alterações afetadas.
- A execução R3 hospedada também resolve, para o SHA do PR, a limitação L-01: R3 em candidata anterior e fora do Linux.

## 7. G-D14-15 — revisão independente final

**Redação aplicável.** O relatório de remediação P4, §20, diz que G-D14-15 "depende da revisão final independente do Claude Code". O AC-23 da pré-análise, proposto, pede "revisão independente no SHA final".

**Resultado.** A revisão foi realizada em 06/12/2026 sobre o HEAD `d910b85`, com inventário de 535 fontes e o SHA canônico acima. O parecer está arquivado em [`bk-023-evidence/closure/independent-closure-audit-d910b85.md`](bk-023-evidence/closure/independent-closure-audit-d910b85.md). A revisão:

- cobriu as 11 tasks, o cenário A/B, a P4/D-14, D-12/R5 e as exclusões;
- conferiu de forma independente o inventário, os cinco pins privados e os sete launchers;
- concluiu `FUNCTIONALLY ACCEPTABLE, FORMAL CLOSURE PENDING`.

A pendência formal apontada pelo parecer foi resolvida pela decisão humana D-20/D-21.

**Conclusão.** Pela redação disponível, G-D14-15 está **atendido para a árvore de fontes `d910b85`**, com três ressalvas:

1. O texto primário da D-14 não está disponível. Se ele exigir alguma forma adicional de atestação (por exemplo, assinatura ou parecer emitido fora da sessão), G-D14-15 volta a ficar pendente até essa forma ser apresentada.
2. Qualquer alteração de fontes depois do `d910b85` exige conferência do delta contra o parecer. O commit documental deste registro altera somente `docs/` e não afeta essa conclusão.
3. O mesmo agente que emitiu o parecer redigiu este registro, depois e por instrução da coordenação. O parecer arquivado é anterior à decisão e não foi alterado.

## 8. Situação da P4 e da D-14

- **P4 (T10/T11):** implementada, com a remediação D-14 validada localmente. R4 passou de 90/5 para 122/122 com foco via CDP e fixture UTC do Panel, preservando as asserções. R1, R2 e R3 estão verdes. O estado documentado anterior era `P4 LOCAL VALIDATION PARTIAL — COORDINATION REQUIRED`, e a única causa material era a R5. Com a D-20, a **P4 fica aceita com limitações documentadas**.
- **D-14:** permanece como decisão histórica. Os gates B1/B2 (G-D14-01/02) estão comprovados nas rodadas registradas. "R5 verde" foi transferido (D-20). G-D14-14 foi adiado para o PR (D-21). G-D14-15 foi atendido conforme §7.

## 9. Limitações residuais

| ID | Limitação |
|---|---|
| L-01 | R3 e R4 foram executados na candidata LF de 533 fontes, em Windows, não no SHA exato `d910b85` nem em Linux. A aplicabilidade é sustentada por análise estática do delta de 12 arquivos |
| L-02 | Não há R5 formal verde (OP-02) |
| L-03 | A qualificação D-12 do laboratório Linux está pendente (OP-01) |
| L-04 | A CI hospedada está pendente (OP-03) |
| L-05 | O provider é um fake determinístico do SDK; não há validação com OpenAI real, nem de qualidade ou grounding do modelo |
| L-06 | A global diagnóstica Linux não inclui os 48 testes HC (39 C.2 e 9 de hardening) nem os 17 PostgreSQL especializados. Os 65 passaram na D-14 final local, sobre a candidata de 533 fontes; depois disso o `d910b85` alterou o scorer de avaliação (ramo POSIX). Também ficam fora os 3 testes exclusivos de Windows, o F07 C01 original e os 60 `integration` |
| L-07 | Os smokes de navegador (Widget, Feedback, Panel) e S-10/S-11 nunca foram reproduzidos no novo ambiente Linux |
| L-08 | Nenhum teste liga diretamente o Feedback produzido pelo pipeline real a uma contagem não nula em Analytics. A S-14 prova o Feedback real e o default fechado com total 0; o Panel prova a agregação com Feedback de fixture ORM em mês elegível |
| L-09 | A latência do EF02 sob carga não está qualificada. Houve 24,98 s e 30,23 s em R5 histórica, sem causa demonstrada |
| L-10 | Os pareceres independentes P1–P3 (`APPROVED WITH DOCUMENTED LIMITATIONS`) são conhecidos apenas por referência e não estão arquivados integralmente |
| L-11 | O texto primário da D-14 e o contrato integral G-D14-xx não estão arquivados (§2) |
| L-12 | O summary de R4 sempre carrega a limitação textual fixa "Original Feedback/Panel failures remain real; D-14 pending" (`backend/tests/systemic_profiles.py`), inclusive em execuções 122/122. É uma inconsistência documental, não uma falha |
| L-13 | S-43A/B (prefork Linux) rodaram no harness da época do P2, e a ausência de redelivery em S-43A vale só para a janela de 42 s observada |
| L-14 | Ficam fora do BK-023, conforme pré-análise §33, item 50: TLS e proxy, múltiplos hosts, carga e DoS, outros navegadores, Redis em cluster ou failover, storage em nuvem e coleta produtiva de logs |
| L-15 | Cinco contêineres residuais históricos `clarus-ef02-*` permanecem inventariados, sem ownership que autorize descartá-los |

## 10. Pendências independentes

Registradas em [`bk-023-operational-pendencies.md`](bk-023-operational-pendencies.md):

- **OP-01:** qualificação operacional D-12.
- **OP-02:** R5 formal.
- **OP-03:** CI hospedada no PR.
- **OP-04:** verificações complementares para integração ou implantação.

Elas não abrem um novo épico e não criam gates além dos já existentes.

## 11. Integridade deste registro

- **Arquivos do commit documental:**
  - este relatório;
  - o registro de pendências;
  - o parecer arquivado em `bk-023-evidence/closure/`;
  - o índice `bk-023-evidence/closure/sha256.json`.
- **Nenhum arquivo foi alterado** em código de produção, testes, workflows, pins, contratos, evidências ou índices históricos.
- **Antes do commit**, foram verificados:
  - o inventário de 535 fontes, igual ao SHA canônico;
  - os cinco pins privados e os sete launchers, iguais aos hashes registrados;
  - os arquivos `SHA256SUMS` das evidências privadas.
