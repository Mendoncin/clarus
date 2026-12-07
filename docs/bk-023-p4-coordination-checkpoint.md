# BK-023 P4 — checkpoint após validação final local D-14

**Validação final local D-14 — PARTIAL / COORDINATION REQUIRED:** F1/F2/F5
tratados; 65/65 especializados e symlink Linux 1/1 PASS. R1 final: 86 pytest +
224 JS + verificador PASS, 533 fontes conferidas. R5 não iniciada: em 60 s,
memória disponível 0,801–1,318 GB e CPU média 28,42%, fora dos gates ≥2,5 GB/≤15%.
Recursos novos descartados por ID; candidata preservada. Aguardar nova decisão
expressa da coordenação. CI hospedada e revisão independente final pendentes.

[relatório final local](bk-023-p4-d14-final-local-validation-report.md) · [Checkpoint atual](bk-023-p4-d14-final-local-validation-checkpoint.md).

## Registro anterior — estado histórico, supersedido acima

**BK-023 D-14 ADDENDUM PART 2 COMPLETE — EF02 DIAGNOSTIC REVIEW PENDING**

Estado atual: 30/30 observações EF02 PASS, sem falhas/erros/timeouts/skips, teste
histórico inalterado/30 s. Diagnóstico separado openai/300 s em 14,519 s e
comparação externa adicional em 17,980 s, ambos com violação correta. Não provam
causalidade histórica. Nenhuma nova R5 ou execução dos 65 PostgreSQL.

Os 66 skips foram complementados com os 65 PASS BK-021 e delta de cinco módulos:
gates seletivos de integração e symlink continuam sujeitos à coordenação.
Git/candidata/340 evidências anteriores preservados; raiz temporária própria
arquivada, verificada e removida; nenhum processo de teste próprio restante.
Parte 1 aprovada com limitações conforme coordenação; revisão independente da
parte 2, resolução EF02, decisões de cobertura e CI hospedada continuam pendentes.

[Relatório da parte 2](bk-023-p4-ef02-diagnostic-report.md) ·
[Checkpoint operacional atual](bk-023-p4-ef02-resumption-checkpoint.md) ·
[Índice próprio](bk-023-evidence/p4-d14/aditivo-ef02-part2/sha256.json).

## Registro histórico da parte 1 — supersedido pelo estado acima

**Import EF06 corrigido e focais 128/128 verdes. Parar antes de EF02.**
BK-023 permanece aberto. Não foram executados os 30 EF02, o diagnóstico de
300 segundos ou R5 global nesta parte. O checkpoint operacional da próxima fase é
[bk-023-p4-ef02-resumption-checkpoint.md](bk-023-p4-ef02-resumption-checkpoint.md).

| Item | Estado comprovado |
|---|---|
| Git | `feat/bk-023-systemic-tests`, HEAD `e6a0d5d`; onze commits P1–P3 preservados; staging vazio; sem commit/push/PR/merge/rebase/amend |
| Código desta parte | Somente `current` em `test_evaluation_phase_ef06_sut.py`: BK-022 → BK-023. Demais bytes/EOL, pins, asserções e código produtivo preservados |
| Candidata atual | Nova cópia LF fora do OneDrive, `source-0558e23bfd9442c988a034f05cd80f3a`; 533 fontes; 532 hashes iguais à candidata R5 anterior; só o arquivo EF06 difere |
| Focais atuais | EF06/SUT 61 + EF06/comparação 31 + EF06/mutações 9 + BK-022 26 + BK-023 1 = **128 passed**, exit 0, zero failed/errors/skips/deselected/not_run; JUnit/JSON conferidos |
| Tentativa focal anterior | 127 passed/1 failed: basetemp dentro da candidata corretamente recusado pelo writer. Preservada; controlador corrigido para caminho longo Windows e raiz externa própria, sem alteração adicional de código |
| EF06 | Finding do import corrigido e validado focalmente; não reescreve a R5 anterior nem constitui confirmação global nova |
| EF02 | Pendente: timeout de 30,2266716 s no caso `[openai]` da R5 anterior. As 12 mutações/plugin passaram naquela global. Fase dos 30 e diagnóstico 300 s não iniciados |
| 66 skips | 26 PostgreSQL/pgvector + 39 C.2 + 1 symlink, preservados e documentados com requisitos, lacunas e condições de bloqueio. Nenhuma dispensa de cobertura inferida |
| R1–R4 anteriores | Mantidos com seus mapas: R1 86 pytest + 224 JS + verificador; R2 209; S-52 três R3 47/47 com inversão exata; R4 Widget PASS, Feedback 60/60, Panel 59/59 e S-10/S-11 verdes. Não repetidos sobre o novo import |
| R5 histórica | `resumption-final`: completa e vermelha, 5.102 passed, 2 failed, 0 errors, 66 skipped, 0 not_run e 60 deselected; exit 1; watchdog sem timeout. Os dois failed históricos continuam nos artefatos originais |
| EF04 anterior | 113 passed, 1 skipped, 18 mutações passed; causalidade dos erros da primeira LF continua sem prova. Não repetido nesta parte |
| Identidades R5 | Originais e suplemento preservados: 5.170 IDs brutos/suplementados únicos, frente a 5.150 na cópia sanitizada original; nenhuma reescrita dos resultados |
| Recursos | Nenhum PostgreSQL/Redis provisionado nesta parte; raiz externa focal arquivada/CRC verificado/removida; candidata e ambas as rodadas preservadas. Recursos históricos e outros worktrees não alterados |
| Integridade | Evidências e índice D-14 anteriores preservados; versões anteriores dos documentos em `aditivo-ef06/history/`; novo índice próprio vincula os focais e documentos desta parte |
| Pendências | Ativação da fase EF02 com seleção/protocolo exatos do aditivo; deliberação das lacunas; revisão Claude Code; futura confirmação global e GitHub Actions somente nos respectivos escopos autorizados |

A população de 30 EF02 e o protocolo de 300 segundos não foram enumerados na
solicitação desta primeira parte. A retomada deve recuperar o texto/lista aprovados,
sem inventar 30 nodeids ou assumir 30 repetições. O timeout produtivo de 30 segundos
permanece intacto; a janela diagnóstica não altera a condição de PASS do teste.

A CRLF interrompida e a primeira LF com INTERNALERROR permanecem resultados
parciais distintos. A R5 completa posterior conserva dois failed porque pertence
à candidata anterior. O focal atual resolve o import localmente; não foi executada
uma global que autorize reduzir retroativamente o total histórico para um failed.

Os skips não contam como cobertura executada. Se o aceite exigir as propriedades
omitidas dos laboratórios ou symlink, será necessária prova válida ou decisão
expressa e delimitada de escopo. G-D14-14 (CI hospedada) e G-D14-15 (revisão
independente) continuam pendentes. Não declarar encerramento do BK-023.

[Relatório atualizado, seção 24](bk-023-p4-remediation-report.md#24-aditivo-d-14--somente-primeira-parte) ·
[Resumo focal final](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/summary.json) ·
[Candidata](bk-023-evidence/p4-d14/aditivo-ef06/candidate-proof.json) ·
[Matriz dos skips](bk-023-p4-skips-review.md) ·
[Checkpoint EF02](bk-023-p4-ef02-resumption-checkpoint.md) ·
[Índice próprio do aditivo](bk-023-evidence/p4-d14/aditivo-ef06/sha256.json).
