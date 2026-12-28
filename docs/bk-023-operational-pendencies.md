# BK-023 — Pendências operacionais independentes

Origem: **BK-023 D-20** e **BK-023 D-21**, de 06/12/2026, aditivo à D-14. Ver o [registro de encerramento](bk-023-closure-report.md).

Estas pendências não fazem parte da aceitação funcional do BK-023 e **não estão cumpridas**, salvo a OP-03 histórica, encerrada por aceitação retroativa. Elas não abrem um novo épico. Cada uma tem uma condição de conclusão finita, e nenhuma cria gate novo além dos que já existem.

| ID | Pendência | Origem | Bloqueia | Estado |
|---|---|---|---|---|
| OP-01 | Qualificação operacional D-12 do laboratório Linux | D-12; piloto D-12 bloqueado | OP-02 | ABERTA |
| OP-02 | R5 formal | D-14 ("R5 verde"), transferida pela D-20 | Qualificação operacional e regressão global formal | ABERTA |
| OP-03 | CI hospedada (G-D14-14): PR do BK-024 e histórico do PR #22 | D-14, adiada pela D-21; critério atualizado pela D-F3-05 | **Integração (merge) do PR** | Histórica: **ENCERRADA** por aceitação retroativa. Corrente: **ATENDIDA em `2d1c0db`**, exigível de novo a cada commit até o merge |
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
um contrato sucessor. Resultados locais não encerram nenhuma delas. O registro
mantém a situação do PR corrente e a decisão histórica.

### OP-03 corrente: PR do BK-024

**Obrigação.** Antes do merge, estes checks precisam estar verdes na execução
hospedada do evento `pull_request`, no último commit do PR:

| Workflow | Jobs |
|---|---|
| `bk022-contracts.yml` | `source-contracts`: contratos históricos e `--current bk024` |
| `bk023-systemic.yml` | `r1`, `r2`, `r3` |
| `ci-gates.yml` | `static`, `migrations`, `image`, `grants` |
| `ci-gates.yml` | `ops`, `ops-host` (sete grupos; cinco até C4), `repro-a`, `repro-b`, `repro-compare` (a partir de C2 a C4) |
| `iac.yml` | `validate` (a partir do Bloco B) |

**Concluída quando houver**, para esse SHA, links das execuções, resultado de cada
job e artefatos sanitizados preservados. Um commit novo no PR exige novas
execuções. As qualificações manuais seguem a [CI do BK-024](bk-024-f3-ci.md) e só
bloqueiam os marcos que as exigirem.

**Estado: atendida em `2d1c0db1d62fba441c84d684562be17b23f414f9`**, com os 20 jobs
obrigatórios aprovados na primeira tentativa, no evento `pull_request` do PR #23.
[Contratos](https://github.com/Mendoncin/clarus/actions/runs/52348479730) ·
[Perfis](https://github.com/Mendoncin/clarus/actions/runs/52348479711) ·
[Merge gates](https://github.com/Mendoncin/clarus/actions/runs/52348479708) ·
[IaC](https://github.com/Mendoncin/clarus/actions/runs/52348479806).
A [qualificação complementar](https://github.com/Mendoncin/clarus/actions/runs/52352071507)
passou no mesmo SHA, com 21 de 21 jobs. Foram conferidos status, passos e metadados.
Os bytes dos artefatos não foram examinados e só estão preservados no GitHub. Os
digests e as datas de expiração estão no
[encerramento da Fase 3](bk-024-f3-encerramento.md#artefatos-hospedados).
O resultado não se estende a commits posteriores: a obrigação continua até o merge.

**Registro anterior, `3213c4054fc07bd3d4b93344e7e99126d15f6a76`.** Atendida na
qualificação de C7, incluindo os sete grupos de `ops-host`, no evento
`pull_request` do PR #23. Metadados dos jobs e artefatos foram conferidos.
A inspeção individual dos bytes dos artefatos segue pendente.
[Contratos](https://github.com/Mendoncin/clarus/actions/runs/52198161915) ·
[Perfis](https://github.com/Mendoncin/clarus/actions/runs/52198161789) ·
[Merge gates](https://github.com/Mendoncin/clarus/actions/runs/52198161852) ·
[IaC](https://github.com/Mendoncin/clarus/actions/runs/52198161836)

**Registro anterior, `fe2580adc5a1c9f1a49e14e0baa6c42536314a32`.** Atendida por
D-F3C-R31, incluindo os sete grupos de `ops-host`. O aceite usa os resultados
e metadados da CI hospedada no PR #23, com ressalva sobre os bytes dos artefatos.
[Contratos](https://github.com/Mendoncin/clarus/actions/runs/52053619802),
[Merge gates](https://github.com/Mendoncin/clarus/actions/runs/52053619845),
[Perfis](https://github.com/Mendoncin/clarus/actions/runs/52053619808) e
[IaC](https://github.com/Mendoncin/clarus/actions/runs/52053619906).
Em `0edde47`, os
[Merge gates](https://github.com/Mendoncin/clarus/actions/runs/52180717440)
falharam em dois grupos de `ops-host`. O diagnóstico e a remediação estão em
[Rede do laboratório](bk-024-f3-operacao.md#rede-do-laboratório).

**Publicações anteriores.** Os checks passaram em `782d68b` e, para C2 a C4,
em `5778922`. Registros de `782d68b` em
[Contratos](https://github.com/Mendoncin/clarus/actions/runs/51365253840),
[Merge gates](https://github.com/Mendoncin/clarus/actions/runs/51365253696),
[Perfis](https://github.com/Mendoncin/clarus/actions/runs/51365253920) e
[IaC](https://github.com/Mendoncin/clarus/actions/runs/51365253747).
[Publicação de C2 a C4](bk-024-f3-operacao.md#publicação-de-c2-a-c4).

**Registro anterior, `5a791b2`** (D-F3C-01). Todos os jobs obrigatórios passaram no PR #23 no conteúdo correspondente, incluindo [IaC](https://github.com/Mendoncin/clarus/actions/runs/51186623189), [Contratos](https://github.com/Mendoncin/clarus/actions/runs/51186623020), [Perfis](https://github.com/Mendoncin/clarus/actions/runs/51186623025) e [Merge gates](https://github.com/Mendoncin/clarus/actions/runs/51186623059). A qualificação complementar mais recente continua sendo a de `711679f`. Detalhes e limitações estão na [qualificação hospedada da IaC](bk-024-f3-iac.md#qualificação-hospedada) e na [qualificação complementar](bk-024-f3-ci.md#qualificação-hospedada).

- Os bytes dos artefatos não foram verificados de forma independente. Eles só estão
  preservados no GitHub, até o fim da retenção.
- **Nova CI é obrigatória antes do merge do BK-024.** Qualquer commit posterior,
  mesmo só de documentação, exige estes checks verdes no novo SHA.

### OP-03 histórica: PR #22

O PR #22 foi integrado em 07/12/2026 (`277d5f2`), com `a3bfd4b` como último
commit e a OP-03 aberta. A coordenação conferiu depois, no GitHub, as execuções no
SHA `a3bfd4bb84485b8e6de9c3ea5bde0e677257f78d`:

| Execução | Resultado |
|---|---|
| [Contratos](https://github.com/Mendoncin/clarus/actions/runs/47847211501) | Aprovado. O log confirma `python -m tests.verify_bk022_sources --current bk023` |
| [Perfis](https://github.com/Mendoncin/clarus/actions/runs/47847211441) | R1, R2 e R3 aprovados, em 4m12s |

| Horário em 07/12/2026 (UTC-3) | Evento |
|---|---|
| 11:53:06 | CI do PR disparada |
| 11:53:14 | Merge em `main`. O commit de merge registra 11:53:13 |

**Conclusão.** Os quatro checks passaram, mas os perfis não haviam terminado quando
o PR foi integrado. A exigência de concluir a CI antes do merge **foi violada**, e a
aprovação posterior não elimina a violação.

**Estado: encerrada em 22/12/2026 por aceitação retroativa expressa da coordenação**
(D-F3A-FINAL-02). A aceitação não estabelece precedente para merges futuros.

Não foram informados o número da tentativa nem a situação dos artefatos `bk023-*`.
O aceite não depende deles.

### Falhas

Uma falha relevante deve ser investigada. Se indicar defeito em fluxo coberto por
T01–T11, pode reabrir a aceitação das alterações afetadas. Falhas são tratadas como
falhas, sem retry, skip ou xfail para obter verde.

## OP-04 — Verificações complementares para integração ou implantação

Nenhuma destas verificações é condição do encerramento funcional. Cada uma só se torna exigível se uma decisão de integração ou implantação a invocar expressamente.

| Item | Ligação com o registro de encerramento | Verificação |
|---|---|---|
| R3/R4 no SHA final e em Linux | L-01 e L-07 | R3 já é coberta pela OP-03. R4 (smokes, S-10 e S-11) não é check obrigatório: roda na qualificação complementar, que passou em `711679f` e `2d1c0db`, ou localmente com Chrome no SHA final, se exigida |
| Testes especializados após o `d910b85` | L-06 | Os 65 PostgreSQL especializados e HC na candidata final; já incluídos na OP-02 |
| Latência EF02 sob carga | L-09 | Já incluída na OP-02 (tempos e alertas acima de 24 s) |
| Provider real | L-05 | Validação com OpenAI real, fora do BK-023, por decisão de produto |
| Ligação Feedback → Analytics | L-08 | Opcional: cenário com Feedback do pipeline real em mês elegível, sem alterar o relógio |
| Arquivamento documental | L-10 e L-11 | Arquivar o texto primário da D-14 e os pareceres P1–P3, se disponíveis |
| Resíduos `clarus-ef02-*` | L-15 | Descarte somente com ownership positivo |
