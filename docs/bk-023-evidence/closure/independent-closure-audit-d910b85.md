<!-- Parecer da auditoria independente de encerramento do BK-023, entregue na sessão de revisão de 06/12/2026 sobre o HEAD d910b85b514def31f5fed442f5e74ad2c798abda. Arquivado sem alteração de conteúdo; removida somente a linha final, conversacional, que oferecia publicar o texto. SHA-256 do texto entregue, incluindo essa linha: 5de31b495617b1396e19b3b983367f1df23eb4b45b1f79e1edea4abbf22f1d58. -->

# BK-023: auditoria independente de encerramento

**Veredito: `BK-023 — FUNCTIONALLY ACCEPTABLE, FORMAL CLOSURE PENDING`**

Os 11 fluxos originais têm execução comprovada. O cenário A/B essencial existe como **um único teste E2E** que passou, e a sensibilidade dele foi confirmada por mutação. O encerramento formal não depende do critério original: ele depende de uma obrigação criada depois pela D-14, a de **R5 verde**, e de dois gates abertos, a CI hospedada (G-D14-14) e a revisão independente final (G-D14-15). A R5 verde não foi cumprida. Para encerrar agora, é preciso uma decisão humana expressa.

**Integridade, verificada por mim:** HEAD `d910b85`, árvore limpa. Recalculei por conta própria o SHA canônico das 535 fontes (`f5071a6c…bd80c`). Os 5 pins privados e os 7 launchers conferem com os hashes registrados. Não alterei nada no repositório nem nas evidências. A única execução foi uma coleta `--collect-only`, sem banco.

---

## A. Matriz de aceitação T01–T11

**Base de evidência comum.** As provas verdes valem para a candidata LF de 533 fontes, com as execuções em `docs/bk-023-evidence/p4-d14/lf-final/`:
- **R3** passou 3 vezes com 47/47, incluindo uma rodada em ordem invertida.
- **R4** passou com 122/122: Widget 1, Feedback 60, Panel 59, S-10 e S-11.
- O ambiente foi Windows com Python 3.13.15, PostgreSQL 18.6/pgvector 0.8.7, Redis e Chrome.

**Diferença entre essa candidata e o HEAD.** São 12 arquivos:
- **Dois de produção**, em `apps/documents/evaluation/` (BK-020, scorer), que estão fora dos fluxos sistêmicos.
- **O harness da R5.** Ele só entra em ação com `profile == "r5-f07"` ou `BK023_PROFILE == "R5"`; isso está em `systemic_support.py` e `conftest.py`.
- **`requirements.txt`, com o pin `lxml`.**

Pela análise estática, a evidência de R3/R4 continua aplicável. Mesmo assim, **nenhuma execução R3/R4 foi feita no SHA exato do HEAD**.

| Task                     | Implementação                                                                       | Evidência                                    | Resultado                                                        | Limitações                                                                                | Status                    |
| ------------------------ | ----------------------------------------------------------------------------------- | -------------------------------------------- | ---------------------------------------------------------------- | ----------------------------------------------------------------------------------------- | ------------------------- |
| T01 upload→resposta      | `test_systemic_pipeline.py` S-01, S-05, S-06 (pdf/docx), S-07                       | lf-final/r3-final-*                          | 3× PASS; mutação M-P1-03 detectada                               | O provider é um fake determinístico do SDK; a S-02 é eager e só diagnóstica               | ACCEPTED WITH LIMITATIONS |
| T02 Widget               | `test_systemic_browser.py::test_S10_widget_real_rag` mais o smoke do Widget         | lf-final/r4-final-candidate                  | PASS; 4 mutações P3 detectadas                                   | Só Chrome; HTTP loopback                                                                  | ACCEPTED WITH LIMITATIONS |
| T03 tenant isolation     | S-03 em chat, widget e integration; S-08; S-04; S-10                                | R3 e R4                                      | PASS; M-P1-01, M-P1-02, M-P1-04 e M-P3-foreign-source detectadas | —                                                                                         | ACCEPTED                  |
| T04 página externa       | S-11: cross-site 127.0.0.1→localhost, CSP do host, frame-ancestors, offline via CDP | R4                                           | PASS; M-P3-host-csp e M-P3-artificial-network detectadas         | Sem TLS nem múltiplos hosts reais                                                         | ACCEPTED WITH LIMITATIONS |
| T05 contexto autenticado | `test_systemic_integration.py` S-12, S-13                                           | R3                                           | 3× PASS                                                          | —                                                                                         | ACCEPTED                  |
| T06 broker               | S-20 a S-25 mais C16 (transport)                                                    | R3; mutações M-R-01 e M-R-02                 | PASS                                                             | Timeouts por operação de I/O, não um prazo fim a fim (D-16)                               | ACCEPTED WITH LIMITATIONS |
| T07 provider IA          | S-30 (4 casos), S-31 (6), S-32, S-33                                                | R3                                           | PASS                                                             | Erros reais do SDK openai, mas sem OpenAI real                                            | ACCEPTED WITH LIMITATIONS |
| T08 retry/idempotência   | S-40, S-41, S-42, S-44; S-43A/B com prefork Linux                                   | R3; `p2-remediation/S43A.json` e `S43B.json` | PASS; M-R-03 detectada                                           | A S-43 rodou no harness da época do P2 (27257be), com visibility_timeout de teste de 20 s | ACCEPTED WITH LIMITATIONS |
| T09 concorrência         | S-04, S-16, S-17, S-18                                                              | R3                                           | PASS                                                             | Barreiras determinísticas, sem carga                                                      | ACCEPTED WITH LIMITATIONS |
| T10 feedback/analytics   | S-14, S-15; S-10 (Feedback no Chrome); smokes Feedback 60/60 e Panel 59/59          | R3 e R4                                      | PASS                                                             | Ver a seção C                                                                             | ACCEPTED WITH LIMITATIONS |
| T11 regressão crítica    | `run_systemic` R1–R4, `systemic_profiles.py`, `bk023-systemic.yml`                  | R1 até 313; R2 209; R3 3×47; R4 122          | PASS localmente                                                  | CI hospedada nunca executada; a R5 formal não está verde                                  | ACCEPTED WITH LIMITATIONS |

**Revisões independentes de P1, P2 e P3.** O veredito `APPROVED WITH DOCUMENTED LIMITATIONS` só aparece por referência ("informados pela coordenação", `bk-023-p4-implementation-report.md:11`). Os pareceres em si não estão arquivados no repositório.

## B. Cenário E2E essencial (Institution A / Institution B)

**Comprovado por um único teste E2E: `test_S10_widget_real_rag`.** Ele percorre a cadeia inteira:
- **Montagem:** `competitive_world` envia o documento A, um segundo documento A2 de A e o documento B pela API real. O worker Celery é real e a indexação usa pgvector.
- **Controle de potência:** sem escopo, o documento B *precisa* vencer o ranking (`B_MUST_WIN_UNSCOPED`). Com `TOP_K=1`, qualquer vazamento devolveria B.
- **Pergunta:** o Widget A faz a pergunta real no Chrome, passando por loader, iframe e API.
- **Verificação em `verify_turn`:**
  - O retrieval capturado está contido nos chunks de A.
  - As fontes persistidas são iguais aos chunks selecionados.
  - O input enviado ao SDK contém o marcador de A e nenhum marcador de A2 ou de B.
  - A resposta persistida é igual à resposta exibida no DOM.
  - A conversa e a sessão do widget pertencem à instituição e ao assistente de A.
- **Sensibilidade:** a mutação `M-P3-foreign-source`, que injeta fontes de outra instituição, é detectada, e o teste volta a passar quando o código é restaurado.

A S-03 cobre o mesmo isolamento nos três canais, e a S-04 cobre A e B simultâneos. **Não há lacuna.** A única ressalva é que a "resposta baseada em A" é gerada pelo fake do SDK. A prova é de contexto autorizado, não da qualidade de grounding de um LLM real, o que já estava fora do escopo (pré-análise §33, item 50).

## C. Situação da P4

- **D-14 implementada e validada localmente.** O foco do Feedback via CDP e a fixture UTC do Panel (`panel_fixture_calendar`) foram corrigidos, e R4 passou com 122/122. Os 5 vermelhos originais estão em `p4/r4` (90/5). Asserts preservados: o diff mostra só ajustes de preparação.
- **D-14 não aprovada formalmente.** O estado final documentado continua sendo `P4 LOCAL VALIDATION PARTIAL — COORDINATION REQUIRED`.
- **Lacuna em T10.** Nenhum teste liga o Feedback gerado pelo pipeline real a uma contagem não nula em Analytics. A S-14 afirma `feedback.total == 0`, porque o mês corrente ainda não é elegível. O Panel prova a agregação com Feedback criado por ORM e datado em um mês anterior. Somadas, as duas provas sustentam a conclusão, porque o Feedback real tem `institution_id` e `created_at` corretos e a consulta filtra por esses campos. Não considero isso indispensável.
- **T11.** A suíte existe, é reproduzível (3× com ordem invertida), detecta regressões (13/13 mutações em S-50) e emite JUnit/JSON com hashes. Ela está **implementada e executada, mas não qualificada operacionalmente**: falta CI hospedada e falta R5.
- **Inconsistência menor.** O summary da R4 sempre carrega o texto "Original Feedback/Panel failures remain real; D-14 pending", porque ele está fixo em `systemic_profiles.py:773`. Isso confunde quem lê uma execução de 122/122.

## D. D-12 e R5

- **A. O que a D-12 garante.** Na pré-análise, a D-12 é a decisão de ambiente: runner, `docker run` e preflight fail-closed. O piloto Linux (`linux-portability/`) tenta qualificar rootless Docker, watchdog systemd e N14. As garantias são sobre o **laboratório**: recursos próprios, atribuição da evidência, ausência de dano a recursos alheios e cleanup por ID. Nada disso diz respeito ao comportamento do produto. O piloto está `BLOCKED — COORDINATION REQUIRED`.
- **B. O que a R5 formal acrescenta à global diagnóstica.**
  - Vínculo com recibos B1, B2 e B3 da candidata.
  - Propriedade C01 do F07 (dump/restore) em um cluster próprio.
  - Os 65 testes PostgreSQL especializados e HC rodando dentro da mesma global, em vez de ficarem como skips.
  - Watchdog e claim de uso único.

  A R5 **não acrescenta nenhum fluxo do BK-023**. A seleção dela é `not integration` (runbook P4), igual à da global diagnóstica.
- **C. São bloqueantes formais?**
  - **D-12:** não como critério de encerramento. A pré-análise marca "Bloqueia impl.: Sim (preflight)". Ela passou a bloquear só de forma indireta, como pré-condição para rodar a R5 em Linux.
  - **R5:** sim, por decisão posterior. A pré-análise §18 diz "encerramento → + R5" e o AC-23 pede "R5 sem nova falha", mas os ACs estão marcados como "propostos, não aprovados". Já `bk-023-p4-remediation-report.md:31,315` registra que a D-14 "aprovou… critérios condicionais de encerramento", com "gate de R5 verde".
  - **Ressalva:** o texto primário da D-14 e a lista completa dos G-D14 **não estão arquivados no repositório**. Só os relatórios do Codex refletem essas decisões. A coordenação deve confirmar a redação.
- **D. Decisão formal necessária.** Um aditivo à D-14 que tire "R5 verde" e a qualificação D-12 Linux das condições de encerramento do BK-023 e as registre como qualificação operacional independente. Esse aditivo aceitaria a global Linux diagnóstica no HEAD `d910b85` como evidência de regressão, com as exclusões listadas, e decidiria o G-D14-14.
- **E. Algum cenário original depende obrigatoriamente de D-12 ou R5?** **Não.** Nenhum dos testes T01–T11 está na seleção da R5.
- **F. O que é a falta de qualificação?** É **ausência de evidência e risco operacional não qualificado**, não um defeito demonstrado. As 2 falhas da R5 histórica (`EF02[openai]` com timeout e `EF06_sut` por import) são testes da BK-020, e ambas passam no HEAD pela global Linux (5.111 passed, 0 failed). O risco residual de latência do EF02 sob carga continua sem qualificação.

## Exclusões da global Linux

Confirmei pela coleta: os 60 testes `integration` são 56 do laboratório sistêmico mais 4 integrações Redis históricas. Total coletado: 5.240.

| Grupo                      | No critério do BK-023?             | Execução válida                                                                                   | Aplica-se ao HEAD?                                     | Bloqueia o funcional?      |
| -------------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------ | -------------------------- |
| 56 sistêmicos (lab)        | **Sim, são a evidência principal** | R3 3×43, R4 S-10/S-11, B1 3, B2 8. Os 4 testes de `readiness` não foram localizados por mim em R3 | Sim, por análise estática do delta                     | Não                        |
| F07 C01 original           | Não (BK-019)                       | Adaptado no B2: 8/8                                                                               | Parcialmente                                           | Não; só bloqueia o gate R5 |
| 4 Redis históricas         | Indireto (T11)                     | Fase histórica da R3, 3×                                                                          | Sim                                                    | Não                        |
| 48 HC + 17 PostgreSQL (65) | Não (BK-020/021)                   | 65/65 na D-14 final local                                                                         | Parcialmente: o `d910b85` mexeu no scorer (ramo POSIX) | Não                        |
| 3 exclusivos de Windows    | Não                                | R5 histórica no Windows, anterior ao `d910b85` (ramo Windows inalterado)                          | Provável                                               | Não                        |
| Smokes de navegador        | Sim (T02, T04, T10)                | R4 122/122                                                                                        | Sim; nunca rodaram em Linux                            | Não                        |

## E. Pendências

- **Bloqueantes do critério original:** nenhuma.
- **Bloqueantes por decisões posteriores (D-14):**
  1. **R5 verde.** Menor ação: o aditivo do item D-D, ou então qualificação D-12 seguida de uma R5 formal. Evidência de resolução: o aditivo assinado, ou um summary R5 com exit 0 no HEAD final.
  2. **G-D14-14, CI hospedada.** Menor ação: autorizar o push e rodar `bk023-systemic.yml` (R1–R3 em Ubuntu), ou adiar formalmente para o pipeline do PR. Evidência: o run verde no GitHub Actions. Esse run também serviria de R3 no SHA exato.
  3. **G-D14-15, revisão independente no SHA final.** Esta auditoria cobre o `d910b85`. Qualquer commit novo exige uma reconferência.
- **Limitações não bloqueantes:**
  - Provider fake.
  - R3/R4 sem execução no SHA exato e sem execução em Linux.
  - A ligação Feedback real → contagem em Analytics está distribuída entre testes.
  - Pareceres de P1–P3 não arquivados.
  - Texto fixo de limitação na R4.
- **Trabalho operacional independente:**
  - Piloto D-12 com rootless, systemd e N14.
  - R5 formal.
  - Latência do EF02 sob carga.
  - 5 contêineres residuais `clarus-ef02-*`.

## F. Veredito

**`BK-023 — FUNCTIONALLY ACCEPTABLE, FORMAL CLOSURE PENDING`**

## G. Plano mínimo de encerramento

1. A coordenação decide sobre o gate "R5 verde" da D-14: mantê-lo, o que exige o piloto D-12 e depois a R5, ou separá-lo por aditivo como qualificação operacional.
2. A coordenação decide o G-D14-14: autorizar o push e rodar R1–R3 hospedado, ou adiar formalmente.
3. Registrar o aceite no HEAD final. Se houver um commit novo, reconferir o delta contra este relatório.

Na minha leitura, D-12 e R5 devem ficar como pendências operacionais separadas: nenhum cenário do BK-023 depende delas. A decisão, porém, é da coordenação e precisa ser expressa.
