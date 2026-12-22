# BK-023 — Pendências operacionais independentes

Origem: **BK-023 D-20** e **BK-023 D-21**, de 06/12/2026, aditivo à D-14. Ver o [registro de encerramento](bk-023-closure-report.md).

Estas pendências não fazem parte da aceitação funcional do BK-023 e **não estão cumpridas**. Elas não abrem um novo épico. Cada uma tem uma condição de conclusão finita, e nenhuma cria gate novo além dos que já existem.

| ID | Pendência | Origem | Bloqueia | Estado |
|---|---|---|---|---|
| OP-01 | Qualificação operacional D-12 do laboratório Linux | D-12; piloto D-12 bloqueado | OP-02 | ABERTA |
| OP-02 | R5 formal | D-14 ("R5 verde"), transferida pela D-20 | Qualificação operacional e regressão global formal | ABERTA |
| OP-03 | CI hospedada (G-D14-14): PR do BK-024 e histórico do PR #22 | D-14, adiada pela D-21; critério atualizado pela D-F3-05 | **Integração (merge) do PR** | ABERTA (as duas partes) |
| OP-04 | Verificações complementares para integração ou implantação | Limitações L-05 a L-15 do registro de encerramento | Somente a decisão de implantação que as invocar | ABERTA |

## OP-01 — Qualificação operacional D-12

**Situação.** O piloto D-12 Linux parou antes de selar a imagem e antes da R1 da rodada, por falta da qualificação formal `docker-rootless-d12-reviewed-v3` exigida pelo controlador aprovado. Não foram criados contêineres piloto nem recibos. O piloto systemd sintético está proposto e não executado. Os relatórios estão na raiz privada local `clarus-bk023/linux-portability/`, fora do repositório.

**Concluída quando houver evidência de:**

- recursos próprios e descartáveis (ID, labels, imagem por digest, tmpfs, loopback);
- preflight fail-closed;
- contenção e prazo do watchdog;
- cleanup por ID exato;
- preservação de N14, dos pins privados e dos launchers;

todos aprovados pela coordenação, sobre o HEAD da candidata.

## OP-02 — R5 formal

**Situação.**

- Última R5 completa (`p4-d14/resumption-final`): 5.102 passed, 2 failed, 66 skipped e 60 deselected, terminando vermelha. As duas falhas são EF02 `[openai]` e EF06 SUT.
- A R5 seguinte não foi iniciada: o gate ambiental recusou.
- A global diagnóstica Linux no `d910b85` (5.111 passed, 0 failed) não substitui a R5.

**Pré-requisitos:** OP-01, B1 → B2/F07 → B3 e R1 verde com o mesmo mapa de fontes, conforme [runbook P4](bk-023-p4-runbook.md).

**Concluída quando houver:**

- uma execução global única, com exit 0, sobre a candidata vinculada aos recibos;
- o C01 original deselected e o adaptador selecionado uma vez;
- os 65 PostgreSQL especializados e HC executados, não skipped;
- o tempo de cada caso EF02 registrado, com alerta para duração acima de 24 s;
- cleanup verificado.

Uma R5 vermelha só reabre a aceitação funcional do BK-023 se a falha demonstrar defeito em fluxo coberto por T01–T11.

## OP-03 — CI hospedada no PR (G-D14-14)

A decisão D-F3-05 (21/12/2026) separou a pendência em duas, porque o critério
original exigia `--current bk023`, que falha por desenho desde que o BK-024 abriu
um contrato sucessor. As duas continuam **ABERTAS**. Resultados locais não
encerram nenhuma delas.

### OP-03 corrente: PR do BK-024

**Obrigação.** Antes do merge, estes checks precisam estar verdes na execução
hospedada do evento `pull_request`, no último commit do PR:

| Workflow | Jobs |
|---|---|
| `bk022-contracts.yml` | `source-contracts`: contratos históricos e `--current bk024` |
| `bk023-systemic.yml` | `r1`, `r2`, `r3` |
| `ci-gates.yml` | `static`, `migrations`, `image`, `grants` |

**Concluída quando houver**, para esse SHA, links das execuções, resultado de cada
job e artefatos sanitizados preservados. Um commit novo no PR exige novas
execuções. As qualificações manuais seguem a [CI do BK-024](bk-024-f3-ci.md) e só
bloqueiam os marcos que as exigirem.

A execução hospedada do HEAD `be781c7`, com os workflows antigos, é a baseline.
Ela não cobre `ci-gates.yml` e não encerra a pendência.

### OP-03 histórica: PR #22

O PR #22 foi integrado em 07/12/2026 (`277d5f2`), com `a3bfd4b` como último
commit e a OP-03 aberta. Os workflows daquele commit já tinham gatilho
`pull_request`. O resultado das execuções nunca foi observado: a API pública
responde 404 para o repositório, e não há `gh` nem artefatos locais. A nova busca
de 21/12/2026, no Bloco A da Fase 3, não achou outra evidência.

**Concluída quando** a coordenação conferir, na interface do GitHub, as execuções
no SHA `a3bfd4b` e registrar o resultado, qualquer que seja, **ou** aprovar uma
exceção por escrito, depois dessa conferência (D-F3A-03). Uma aprovação do PR do
BK-024 não substitui esse registro.

**Conferência, só de leitura:**

1. No PR #22, abrir **Checks** e confirmar que o último commit é `a3bfd4b`.
2. Em **Actions**, localizar as execuções desse commit nos eventos `push` e
   `pull_request`: contratos, `r1`, `r2` e `r3`.
3. Registrar link, evento, data, resultado de cada job e número da tentativa. Se
   houve repetição, registrar também o resultado da primeira.
4. Baixar os artefatos `bk023-*` que ainda existirem. Registrar os expirados.
5. Se não houver execução, registrar isso como resultado e levar à coordenação. Não
   repetir a execução antiga: ela não provaria o que ocorreu antes do merge.

### Falhas

Uma falha relevante deve ser investigada. Se indicar defeito em fluxo coberto por
T01–T11, pode reabrir a aceitação das alterações afetadas. Falhas são tratadas como
falhas, sem retry, skip ou xfail para obter verde.

## OP-04 — Verificações complementares para integração ou implantação

Nenhuma destas verificações é condição do encerramento funcional. Cada uma só se torna exigível se uma decisão de integração ou implantação a invocar expressamente.

| Item | Ligação com o registro de encerramento | Verificação |
|---|---|---|
| R3/R4 no SHA final e em Linux | L-01 e L-07 | R3 já é coberta pela OP-03. R4 (smokes, S-10 e S-11) não é job de CI: execução local com Chrome no SHA final, se exigida |
| Testes especializados após o `d910b85` | L-06 | Os 65 PostgreSQL especializados e HC na candidata final; já incluídos na OP-02 |
| Latência EF02 sob carga | L-09 | Já incluída na OP-02 (tempos e alertas acima de 24 s) |
| Provider real | L-05 | Validação com OpenAI real, fora do BK-023, por decisão de produto |
| Ligação Feedback → Analytics | L-08 | Opcional: cenário com Feedback do pipeline real em mês elegível, sem alterar o relógio |
| Arquivamento documental | L-10 e L-11 | Arquivar o texto primário da D-14 e os pareceres P1–P3, se disponíveis |
| Resíduos `clarus-ef02-*` | L-15 | Descarte somente com ownership positivo |
