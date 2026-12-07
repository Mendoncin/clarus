# BK-023 P4 — checkpoint final local D-14

**BK-023 P4 LOCAL VALIDATION PARTIAL — COORDINATION REQUIRED**

CP-1 completo: F1/F2/F5 tratados. CP-2 completo: 65/65 especializados PASS,
infra própria descartada. CP-3 completo: symlink histórico 1 PASS em Linux/ext4,
lab/venv próprios removidos. R1 final: 86 pytest +224 JS +verificador PASS.
CP-4 bloqueado: disponível 0.801–1.318 GB,
CPU média 28.42% em 60 s, com PG/Redis próprios ativos.
CP-5: **R5 NÃO INICIADA**, zero novas globais, autorização única não consumida.
Par de admissão já descartado por IDs verificados; nove históricos intactos/parados.

## Recuperação obrigatória somente de leitura

1. Conferir worktree clarus-bk023, branch feat/bk-023-systemic-tests, HEAD
   e6a0d5d0627d576fb1036f5071ec79b73a79cda1, onze ancestrais, staging vazio e
   17 rastreados modificados preexistentes. Não fazer reset/clean/commit/publicação.
2. Ler relatório final, CP-1..CP-5 e sha256.json de final-local-validation.
   Validar hashes; resolver versões antigas via document-succession.json/history,
   sem reescrever índices anteriores. Consultar também baseline-document-drift.json:
   a seção 25 ausente no baseline foi recuperada em snapshot aceito pelo SHA
   exato do índice da parte 2; ambas as versões foram preservadas.
3. Recuperar `docs/bk-023-evidence/local-only/p4/d14/final-local-validation/final-candidate.json`.
   Candidata preservada: `clarus-bk023-source-c03eaaef3ce54cffa7ca78ecd2ebafd4` em LOCALAPPDATA/Temp Windows, fora do OneDrive,
   com owner e mapa 533. Usar caminho longo, não alias 8.3. Nenhum gate antigo foi
   copiado. Conferir todos os hashes e worktree LF antes de atribuir novas provas.
4. Manifests specialized-state.json, linux-state.json e preflight-services-state.json
   são **históricos, recursos já removidos**. Não executar seus controladores ou
   reutilizar IDs/raízes. ZIPs privados possuem evidências e hashes de originais.
5. Inventariar executores Windows/WSL e resíduos históricos clarus-ef02-* somente
   por leitura; não há autorização para remover antigos sem ownership positivo.
   Candidata final e anteriores foram preservadas; nenhum executor próprio permanece.

## Condição de retomada

**Aguardar nova decisão expressa da coordenação.** Falhou o gate obrigatório de
2,5 GB disponíveis e CPU média ≤15%. Não repetir a janela/R5 por tentativa, reduzir
limiar, fechar apps alheios ou alterar OneDrive/Defender/memória/swap. O usuário
pode liberar recursos manualmente e apresentar a decisão de retomada.

Depois da nova decisão, preparar recursos novos e gates reais B1 → B2/F07 → B3,
com R1 correspondente e seleção real not integration/C01 1:1. Nenhuma nova prova
B1/B2/B3 foi produzida depois da recusa ambiental. Confirmar compatibilidade D-12.
Medir ambiente com serviços finais efetivos e telemetria essencial antes da global.

O monitor de 60 s desta rodada comprova **preflight**, não monitoramento global
contínuo. Antes da R5, finalizar seu ciclo contínuo externo e associação de
processos/intervalos quando viável, registrar sys.executable/base/purelib/venv/
temporários/pycache no summary, extrair todos os EF02 e formalizar alertas >24 s.
Não inserir plugin intrusivo no scorer. Se houver mudança de harness, congelar
novos hashes e revalidar R1; não usar as provas atuais como identidade diferente.

Manter timeout original de 30 s e watchdog externo 10800 s. Uma global apenas,
sem outras suítes pesadas. Falha permanece falha, sem retry/skip/xfail. Verde com
EF02 >24 s exige decisão de risco. Não há aprovação automática P4/BK-023.

R2 209, S-52 3×47 e R4 smokes são provas anteriores com análise de aplicabilidade,
não novas execuções. R5 histórica mantém 5102 PASS/2 FAIL/66 SKIP/60 deselected.
Parte 2 aprovada com limitações conforme parecer recebido; revisão independente
final e duas workflows hospedadas continuam pendentes. Nenhum commit/push/PR
autorizado; não usar identidade de IA para autoria/coautoria Git.

[Relatório completo](bk-023-p4-d14-final-local-validation-report.md).
