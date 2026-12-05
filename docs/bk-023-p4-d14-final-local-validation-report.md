# BK-023 P4 — validação final local D-14

**BK-023 P4 LOCAL VALIDATION PARTIAL — COORDINATION REQUIRED**

F1/F2/F5 foram tratados. **65/65 PostgreSQL especializados passaram** e o teste
histórico de symlink passou na única tentativa Linux. A candidata LF final tem
533 fontes verificadas; R1 passou com **86 pytest + 224 JS + verificador**.
**R5 não foi iniciada**: o gate ambiental obrigatório falhou em memória e CPU.
Não houve commit, publicação, alteração produtiva, de pins ou asserções. BK-023
permanece aberto; esta rodada não aprova P4.

## 1. Autoridade e escopo

Instrução expressa da coordenação nesta sessão, após o parecer fornecido
`D-14 ADDENDUM PART 2 APPROVED WITH DOCUMENTED LIMITATIONS`. Autoriza documentação,
65 especializados novos, tentativa Linux e uma única global condicionada aos
gates. Não autoriza produção/publicação. O parecer anterior não substitui a
revisão independente final desta árvore. A regra de memória ≥2,5 GB e CPU ≤15%
é obrigatória; não se usou exceção documental para iniciar R5.

## 2. Git inicial/final e preservação

Worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD
`e6a0d5d0627d576fb1036f5071ec79b73a79cda1`; onze commits P1–P3 confirmados como
ancestrais. Staging vazio; os mesmos 17 arquivos rastreados modificados foram
preservados. Tracked/untracked/ignored foram capturados no baseline privado.
Os índices anteriores conferiram: P4 148 artefatos; D-14 319; parte 1 19;
parte 2 86. Os 662 artefatos públicos anteriores foram inventariados para
comparação final. Snapshots dos seis documentos anteriores e dos documentos
no CP-1 foram preservados; índices históricos não foram reescritos.
Nenhum outro worktree ou recurso histórico foi alterado. Nenhuma operação Git
de autoria ocorreu, nem uso de identidade de IA como autor/coautor.

## 3. F1 — evidência BK-022

Confirmados os logs: BK-021 **65 PASS/140,64 s**; BK-022 inicial
**65 PASS/482,40 s** e remediation-01 **65 PASS/305,78 s**, ambos exit 0.
Os logs BK-022 só têm pontos/contagens; não contêm nodeids ou JUnit. A identidade
dos três módulos vem de comando e overlay complementares, com limitação explícita.
O overlay mais recente confirma indexing/processing/embeddings/rag/generation/
signals iguais ao HEAD. O diff de backend/apps entre 5a0cee0 e e6a0d5d é vazio.
Não se atribuiu a execução histórica à árvore atual nem se inventaram nodeids.

## 4. F2 — latência EF02 generalizada

Recálculo nominal dos seis casos nas R5 históricas mostra fatores aproximadamente
1,2×–2,4× frente à mediana pytest/call controlada; django.db.models chegou a
**24,9816154 s** na R5 completa. Openai teve timeout em duas de três tentativas
globais (duas incompletas, uma completa vermelha). As 30 controladas passaram;
mediana openai run_scoring 14,67 s e máximo 19,45 s. CPU/wait dos scorers controlados
ficou aproximadamente 0,92–1,00. A amostra é predominantemente trabalho de CPU,
mas não refuta I/O/paginação na R5 anterior sem telemetria. Pressão de memória é
plausível, não causa provada. Não se declarou EF02 causalmente resolvido.

## 5. F5 — aplicabilidade e delta real

Análise ampliada a settings/base.py, signals.py, config/observability/*,
conftest.py e demais módulos apps/config do diff real. Delta posterior BK-022:
operations.retry_pending, celery_signals, enums events, metrics e opções Redis.
Guards HC05–08/catálogo têm suporte histórico mais direto. C23 e R5 interno C.2
exercitam pipeline/contexto e foram revalidados. C17 foi revalidado, com ressalva:
ele prepara/indexa antes de injetar 429 em run; PASS não demonstra especificamente
o ramo retry_pending de indexing. C18/C21 não o chamam diretamente nos caminhos
revistos. O laboratório eager PostgreSQL não substitui prova de publicação real
de retry no broker. Nenhuma dessas ressalvas reduziu a seleção autorizada de 65.

## 6. Laboratório PostgreSQL especializado

Contêiner pgvector/PostgreSQL 18 novo, imagem/tag/ID/digest registrados, labels
BK-023 próprios, bridge sem privilégio, tmpfs e porta só loopback. Preflight D-12
antecedeu conexões e DDL; cluster_name clarus_hc_* coincide com a variável.
Bancos clarus_eval_*/test_clarus_eval_* próprios; roles/ownership usados pelas
fixtures originais. Provider original fake_sdk e guard de rede externos ativos.
Sem .env. Não se usou F07 nem qualquer dos nove históricos. As adaptações foram
de infraestrutura: settings exatos e guardas de lifecycle antes de create/drop/
flush; fontes e asserts dos testes não foram modificados.

## 7. Seleção, execução e cobertura dos 65

Coleta real: **65 únicos, zero deselections**, igualdade exata com os 65 skips
PostgreSQL da R5 histórica (17 + 9 + 39). Execução serial única, sem retries,
xfails ou skips: **65 PASS, 0 FAIL/ERROR/skip/not_run**, exit 0.
Pytest **132,69 s**; controlador monotônico **140.632122 s**.
Inclui C17, C23, R5 interno C.2, guardas, catálogo/papéis e propriedade de chunks.
JUnit/JSON/log reais conservam nodeids e fases. As durações históricas são
referências ambientais, não critérios nem prova causal de desempenho.

## 8. Cleanup especializado / CP-2

Executores terminados; nenhum client backend/worker próprio remanescente,
apenas bancos permitidos e privilégios seguros do role fase C. Container revalidado
e removido por ID exato; raiz própria arquivada, CRC e SHA por arquivo conferidos
antes de remoção. Nove históricos permanecem com os mesmos IDs e parados.

## 9. Symlink Linux / CP-3

Nodeid original `backend/tests/test_evaluation_phase_ef04.py::test_H1_symlink_escape`.
Filesystem ext4 nativo WSL Ubuntu 24.04, não NTFS/DrvFS. **1 PASS**, exit 0,
zero erros/skips, única tentativa (pytest 32,50 s; medição monotônica do driver
34,147168 s). Python Linux **3.12.3**, Django 6.1.2 e pins
diretos preservados; venv novo, sem copiar o Windows e sem mudar o host.
A diferença de Python impede alegar paridade integral com Windows/R5 ou CI;
a propriedade de symlink foi exercitada pelo teste original no filesystem adequado.

Link e alvo real ficaram dentro do laboratório. Auditoria observou o link do
teste e dois aliases current do pytest; todas as resoluções foram verificadas
como próprias. Fixtures/oráculo originais permaneceram offline. Setup inclui
produção histórica de artefatos; não é só um probe de os.symlink. JUnit/JSON reais
preservados, fontes 533 iguais antes/depois. Laboratório/venv/temporários foram
arquivados na extensão necessária às evidências e removidos com contenção.

## 10. Candidata LF e R1

Nova cópia isolada `clarus-bk023-source-c03eaaef3ce54cffa7ca78ecd2ebafd4`, fora do OneDrive,
com mesmos 533 hashes da candidata aprovada nas partes 1/2 e usada nos 65.
Cópia sem hardlinks de fontes já canônicas Git/LF, sem .env/manifests privados
ou gates anteriores. Worktree comparado somente por EOL, sem normalizá-lo.
Código contém C01 seguro, F07 protegido, runner/watchdog, smokes corrigidos,
CI-H01, evidências e import EF06 autorizado. Nenhuma fonte mudou nesta rodada.

R1 nesta cópia: **86 pytest + 224 JavaScript + 1 verificador**, exit 0;
mapa idêntico ao congelado. Gates C01 negativos e contratos estão nessa seleção.
Não foram copiadas atestações B1/B2 antigas para validar recursos novos.
Novos B1 real → B2/F07 → B3/global não foram iniciados após a recusa ambiental.

## 11. R2/R3/R4 e S-52

Comparação completa dos mapas encontrou os mesmos três deltas frente às provas
anteriores: import EF06; coletor systemic_evidence.py capturando monotonic para
G07; seu controle R1. Produção/config/UI e corpos selecionados dos demais perfis
estão iguais. Coletor/contratos foram revalidados em R1; não se justificou repetir
R2/R3/R4. Permanecem provas anteriores atribuídas a suas fontes: R2 **209 PASS**;
R3/S-52 **3×47/47** com inversão exata; R4 Widget PASS, Feedback **60/60**,
Panel **59/59**, S-10/S-11 PASS. Não são novas execuções da candidata atual.

## 12. Condições representativas antes da R5

Depois das demais suítes, foram criados **outro PostgreSQL e outro Redis** próprios,
com imagens prescritas, tmpfs/loopback, ID/labels, system_identifier/run_id e
sentinela verificados. Ambos ativos durante toda a janela de admissão, sem
workload de teste concorrente. Esse par normal bk023 representa os processos
de serviço; F07 e as provas caras só seriam habilitados após admissão ambiental.
Não foi apresentado como preflight B1/B2/B3 completo de uma R5 que não começou.

Janela monotônica **59.999190 s**, **61 amostras**:

| Métrica | Observado | Gate |
|---|---:|---:|
| Memória física disponível mínima | 0.801 GB | ≥2,5 GB |
| Memória disponível média / máxima | 0.990 / 1.318 GB | preferível ≥3 GB |
| CPU média na janela | 28.42% | ≤15% |
| Outra suíte própria ativa | nenhuma | nenhuma |
| Telemetria essencial | disponível | obrigatória |

Memória é ullAvailPhys do GlobalMemoryStatusEx, não memória estritamente livre.
CPU deriva dos deltas GetSystemTimes da janela, sem comparar relógios WSL/Windows.
Ambos os critérios quantitativos falharam. **Admissão bloqueada**, sem ajuste
de limiar, encerramento de app alheio, configuração de memória/swap ou proteção.

## 13. Telemetria e limites causais

Coleta passiva de CPU, disponível, commit charge/limite, page faults, page reads/
pages input, fila/atividade de disco e working sets agregados WSL/vmmem/Docker.
OneDrive/Defender observados apenas por presença/CPU/I/O, sem mudança de estado
ou alegação de modo de sync/scan. Não se publicaram comandos/processos pessoais.
Overhead observado por amostra: mediana 0.007570 s,
máximo 0.026221 s; sem controle causal sem observador.
O sidecar identifica Python/sys.executable/sys._base_executable, purelib, venv,
temporários e pycache. Venv/purelib Windows permanecem no OneDrive; fontes/base/
temporários fora; timeout/scorer originais intactos.

Commit charge observado 15.506–16.030 GB,
limite 17.589 GB. Page faults incluem soft/hard;
page reads/pages input registrados à parte. Esses dados demonstram condições
atuais insuficientes para o gate, não causalidade dos timeouts históricos.
Não há telemetria durante R5 nesta rodada, porque não houve R5.

## 14. R5 / CP-4 / CP-5 e EF02

**Zero lançamentos globais novos.** A autorização de uma execução não foi
consumida. CP-4 registra bloqueio ambiental; CP-5 registra NOT_STARTED com cleanup.
Não existe JUnit global novo, nem contagens/incompletude inventadas para a suíte
não iniciada. A coleta histórica 5.230/5.170/60 é referência, não nova coleta.

A R5 anterior conserva **5.102 PASS, 2 FAIL, 66 SKIP, 0 ERROR/not_run,
60 deselected**, exit 1. EF06 mantém sua correção focal 128 PASS e inclusão futura;
EF04 mantém a limitação causal da LF antiga, apesar dos PASS posteriores.
Nenhum timeout EF02/asserção foi alterado. Limiar formal **>24 s** foi definido
antes da admissão; sem R5 nova, não há durações/alertas globais novos.
O caso histórico django.db.models a 24,98 s e openai a 30,23 s continuam riscos.

## 15. Cleanup de admissão e resíduos

Par PG/Redis de admissão revalidado e removido por IDs exatos, depois de confirmar
zero clients/workers, bancos somente iniciais, broker/cache vazios e só sentinela
em DB2. Media vazia; raiz privada arquivada/CRC+SHA conferidos/removida.
Nove históricos novamente confirmados intactos/parados. Candidata final preservada.
Chrome/PostgreSQL externos não receberam encerramentos ou operações.
**Cinco** restos históricos clarus-ef02-* foram inventariados sem remoção:
não há ownership desta rodada que autorize descartá-los. Docker Desktop foi
iniciado para os laboratórios e permanece como serviço compartilhado do host;
não é contêiner BK-023 remanescente nem foi encerrado para melhorar as métricas.

## 16. Evidências e segurança

Diretório exclusivo `docs/bk-023-evidence/p4-d14/final-local-validation/`.
Originais/credenciais/manifests/ZIPs privados em local-only da mesma rodada;
publicáveis guardam identidades sanitizadas, logs e JUnit/JSON reais.
Foi encontrada uma deriva documental **já presente no baseline**: o relatório
principal estava sem a seção 25 e não correspondia ao hash de documento do índice
da parte 2 (os outros cinco documentos correspondiam). A versão encontrada foi
preservada, e a versão histórica completa foi recuperada usando o texto da
seção da sessão anterior, aceita **somente após igualdade exata com o SHA-256
pré-existente 66a43617a829b2d857c611dc2048a68d5984f382d6628245b74312fc2dcfd2be**.
Ambas as versões estão em history; o registro baseline-document-drift.json
distingue a recuperação de evidência original. A causa da ausência não foi
demonstrada. Nenhum índice antigo ou resultado de teste foi alterado. A seção
histórica foi reintegrada ao relatório corrente antes da seção 26.

Índice SHA próprio sem autorreferência, sucessão documental e auditoria final
preservam todas as evidências e índices anteriores. Não se reescreveu o vermelho.

## 17. Ocorrências classificadas

Adaptação de caminho do Docker; ensurepip ausente resolvido apenas no venv Linux
novo; cleanup Linux recusado antes dos efeitos ao observar aliases pytest extras,
depois contido por origem/destino exatos. Não causaram repetição de testes ou
mudança de asserts. O bloqueio material remanescente é ambiental; não é falha
funcional provada nem resultado global.

## 18. Gates locais

| Gate | Estado |
|---|---|
| 1 — Especializados | Satisfeito: 65/65, cobertura nominal reconciliada |
| 2 — Symlink | Satisfeito localmente: teste original PASS em Linux nativo |
| 3 — Ambiente | **Não satisfeito:** disponível e CPU fora dos limites |
| 4 — R5 | **Pendente:** não iniciada, nenhuma aprovação global nova |
| 5 — EF02 | Timeout 30 s preservado; validação/alertas globais pendentes |
| 6 — Segurança | D-12/isolamento/cleanup preservados; gates novos C01/F07 antes da global ainda necessários |
| 7 — Evidências | JUnit/JSON/seleção/hashes conferidos; relatório sujeito à revisão independente |
| 8 — Git | HEAD/onze commits/staging preservados, nenhuma publicação |

## 19. Gates externos e riscos residuais

**GitHub Actions hospedado PENDENTE**, mediante autorização separada de publicação.
**Revisão independente final Claude Code PENDENTE.** Pareceres anteriores não
aprovam automaticamente a árvore/rodada nova. Riscos: recorrência EF02 sob carga,
causa não demonstrada, recursos reais F07 e global ainda não revalidados nesta
rodada, alertas >24 s e limitações anteriores EF04. O PASS dos 65 não comprova
cobertura de todos os ramos retry/publicação Redis.

## 20. Encaminhamento

A coordenação deve decidir como obter condições de host adequadas; o usuário
pode encerrar manualmente aplicações pesadas não essenciais. Não reduzir os
limites ou desativar proteções. **Aguardar nova decisão expressa** antes de novo
preflight/R5. Na retomada: recuperar candidata/533 hashes, conferir executores e
recursos, preparar B1 → novo F07/B2 → B3, finalizar observador contínuo/identidade
do summary e alertas EF02 sem instrumentar o scorer, repetir R1 se houver mudança
de harness e medir novamente com os serviços efetivos antes de consumir a única
global autorizada. Não executar outra suíte pesada em paralelo nem repetir R5
automaticamente. Sem commits/push/PR/merge/rebase/amend/reset destrutivo/clean.

[Checkpoint operacional](bk-023-p4-d14-final-local-validation-checkpoint.md) ·
[Índice desta rodada](bk-023-evidence/p4-d14/final-local-validation/sha256.json) ·
[Matriz de skips](bk-023-p4-skips-review.md) ·
[CP-1](bk-023-evidence/p4-d14/final-local-validation/CP-1-documentation.json) ·
[CP-2](bk-023-evidence/p4-d14/final-local-validation/CP-2-specialized.json) ·
[CP-3](bk-023-evidence/p4-d14/final-local-validation/CP-3-symlink.json) ·
[CP-4](bk-023-evidence/p4-d14/final-local-validation/CP-4-R5-preflight.json) ·
[CP-5](bk-023-evidence/p4-d14/final-local-validation/CP-5-R5.json).
