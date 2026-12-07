# BK-023 — D-14 aditivo, parte 2: diagnóstico controlado EF02

**D-14 ADDENDUM PART 2 APPROVED WITH DOCUMENTED LIMITATIONS**

Parecer recebido na instrução atual da coordenação. O complemento F2/F3/F4 ao
final corrige a análise generalizada de latência; a execução controlada abaixo
é histórica. A validação final local foi parcial por gate ambiental, sem nova
R5: ver [relatório final local](bk-023-p4-d14-final-local-validation-report.md).

Em 04/12/2026, os seis casos históricos passaram nas cinco rodadas:
**30 PASS, 0 FAIL, 0 ERROR, 0 timeout, 0 skip**, sem retry. O diagnóstico separado
openai com limite de 300 s completou em **14,519 s**, com a violação esperada.
Uma comparação adicional fora do OneDrive completou em **17,980 s**.
Os dois diagnósticos não integram as 30 observações históricas. Não houve nova
R5 global, execução dos 65 PostgreSQL especializados, alteração de código
produtivo, testes históricos, timeout padrão, pins, asserções ou segurança.

Há margem favorável nesta amostra. Não demonstra a causa do timeout anterior
nem resolve automaticamente o finding EF02. A R5 histórica permanece completa
e vermelha; BK-023 permanece aberto.

## Identidade e autoridade

Worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD
`e6a0d5d0627d576fb1036f5071ec79b73a79cda1`, staging vazio, onze commits P1–P3
preservados. Os mesmos 17 arquivos rastreados já modificados após a parte 1
continuam modificados. Não houve commit, publicação ou operação em outro worktree.

A coordenação informou o parecer `D-14 ADDENDUM PART 1 APPROVED WITH DOCUMENTED
LIMITATIONS`. Não foi localizado um arquivo contendo esse parecer específico;
sua autoridade nesta etapa é a instrução recebida. Os 128 focais não foram repetidos.

Reutilizou-se a candidata LF da parte 1:
`%LOCALAPPDATA%\Temp\clarus-bk023-source-0558e23bfd9442c988a034f05cd80f3a`.
Seus **533 hashes** foram conferidos antes, entre sessões e ao final; equivalem
ao worktree após normalização CRLF→LF. Inclui o import EF06 corrigido. Não é
a identidade da R5 anterior ao import. Mapa de fontes SHA:
`9bded07263cc91fa654c32bb7a4436bf7f9b6c5d2209c7a1ac404ebbeedc8a17`.
Ambiente principal SHA:
`e975444c08d59bd9e4b867b961fc02872ff940593973b26a647ddd45d52876db`.

## Seleção e protocolo

Os quatro parâmetros foram confirmados no código de EF02 e em coleta pytest
real. Os seis nodeids completos, justificados antes da execução, são:

1. `backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[openai]`
2. `backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[django]`
3. `backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[psycopg]`
4. `backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[django.db.models]`
5. `backend/tests/test_evaluation_phase_ef02.py::test_golden_complete_evaluation[G-01]`
6. `backend/tests/test_evaluation_phase_ef02.py::test_golden_complete_evaluation[G-05]`

G-01 controla o cenário de `request_payload` usado pelas quatro injeções, sem
módulo proibido. G-05 é o golden existente de grupos múltiplos/AND e cobertura
esperada 2/3. Ambos exercitam uma chamada `run_scoring` e a igualdade exata com
o oráculo independente. Não foram criados substitutos simplificados.

Foram cinco sessões novas, seis casos em cada uma, serialmente, sem xdist,
retries, `-x` ou outra suíte pesada própria em paralelo. Ordem efetiva:

| Rodada | Ordem (abreviações dos nodeids acima) |
|---|---|
| 1 | openai → django → psycopg → django.db.models → G-01 → G-05 |
| 2 | django → psycopg → django.db.models → G-01 → G-05 → openai |
| 3 | psycopg → django.db.models → G-01 → G-05 → openai → django |
| 4 | django.db.models → G-01 → G-05 → openai → django → psycopg |
| 5 | G-01 → G-05 → openai → django → psycopg → django.db.models |

São cinco das seis rotações possíveis, sem contrabalanceamento completo.
Fixtures de sessão foram recriadas por rodada e compartilhadas dentro dela,
como historicamente definidas. A coleta não executou corpos e não conta como PASS.

## Ambiente e medição

Windows 11 build 26200, AMD64/64 bits, oito CPUs lógicas, Python **3.13.15**.
O venv efetivo, `sys.executable` e `sys.prefix` ficam em
`%USERPROFILE%\OneDrive\Documentos\Portfólio\Clarus\venv`; o executável é
`Scripts\python.exe` e `purelib` é `Lib\site-packages`, também no OneDrive.
O `sys._base_executable` é `%LOCALAPPDATA%\Programs\Python\Python313\python.exe`
e `sys.base_prefix` é seu diretório, fora do OneDrive. O scorer usa esse executável
base e as dependências do purelib identificado, conforme o código original.

Candidata e todos os temporários ficaram em `%LOCALAPPDATA%\Temp`, fora do
OneDrive. No pai, `sys.pycache_prefix=None`, `-B`/`PYTHONDONTWRITEBYTECODE`.
Os filhos conservaram `-I -B -S`, `-X pycache_prefix=<temporário próprio>` e o
isolamento original. `-B` desativa escrita de bytecode; não elimina leitura,
importação ou operações de metadados. O ambiente registra versões das **59
distribuições**, disco livre, RAM e preflight. Paths completos ficam nos
originais privados; somente o perfil de usuário foi redigido na cópia pública.

Não havia executor de testes próprio ativo em Windows/WSL no preflight.
Não se criou PostgreSQL/Redis. Bloqueios Django/SDK históricos ficaram ativos;
a configuração usa dados sintéticos e porta de banco indisponível. Nenhum
processo alheio foi encerrado ou configuração/proteção global modificada.

Tempos usam `perf_counter_ns` monotônico Windows; não se compararam timestamps
com WSL. O observador externo delegou os mesmos argumentos/resultados/exceções
no pai e mediu `run_scoring`, `_exchange`, criação/wait do processo, fases pytest
e fixtures. A referência subprocess foi interceptada apenas no cliente, sem
patch global ou modificação de fontes/hooks/flags do filho. Timeout **30** foi
conferido em todas as 30 chamadas históricas; **300** somente nos dois diagnósticos.
O wait do filho é o trecho sujeito ao limite: setup pytest, preparação no pai e
verificação posterior do golden não são esse wait.

Telemetria nativa somente de leitura (GetSystemTimes, GlobalMemoryStatusEx,
PDH de disco, GetProcessTimes/GetProcessIoCounters) foi coletada a aproximadamente
1 Hz. Não se instalou psutil. Custo mediano de amostra: 0,000519 s, máximo
0,044090 s; serialização adiciona algum custo pytest. Não há controle sem observador.

## Resultados e dispersão

Segundos monotônicos de **run_scoring**, rodadas 1–5. Desvio padrão populacional.
Cada linha: **5 PASS / 0 FAIL / 0 ERROR / 0 timeout**. Nenhuma amostra descartada.

| Caso | Cinco durações | Média | Mediana | Mínimo | Máximo | Desvio padrão |
|---|---|---:|---:|---:|---:|---:|
| openai | 19,450; 14,566; 14,561; 14,668; 14,960 | 15,641 | 14,668 | 14,561 | 19,450 | 1,910 |
| django | 8,295; 6,150; 6,839; 6,626; 6,528 | 6,888 | 6,626 | 6,150 | 8,295 | 0,738 |
| psycopg | 11,404; 9,777; 9,745; 9,781; 10,650 | 10,271 | 9,781 | 9,745 | 11,404 | 0,662 |
| django.db.models | 13,150; 11,278; 11,158; 11,432; 11,801 | 11,764 | 11,432 | 11,158 | 13,150 | 0,726 |
| G-01 | 10,481; 9,665; 8,710; 9,720; 9,903 | 9,696 | 9,720 | 8,710 | 10,481 | 0,571 |
| G-05 | 9,152; 9,221; 8,662; 9,051; 9,229 | 9,063 | 9,152 | 8,662 | 9,229 | 0,211 |

O JSON estatístico também inclui as cinco durações de pytest/call e child/wait,
média/mediana/extremos/desvio/amplitude de cada medida. JSON/CSV nominal preservam
ordem global, nodeid, rodada, candidata, ambiente, PIDs launcher/executor/scorer,
exceção, timeout, fases e telemetria. As pastas round-1 a round-5 conservam logs,
JUnit real, JSON pytest e runtime completo. Não há JUnit sintético.

Nos 20 negativos, `ScoringProcessError` é a exceção **esperada**:
`operational_boundary_violated`, fase `complete`, módulo solicitado proibido e
raiz realmente carregada de `__init__.py`. Não é erro do teste. Os dez goldens
passaram pelas asserções originais de métricas e igualdade com o oráculo.

Openai foi consistentemente mais lento. Inventários constantes por caso:
1.103 módulos/1.095 eventos de import para openai; 424/416 django; 560/551 psycopg;
672/664 django.db.models; goldens 419/411. É diferença de trabalho observada,
não medição causal de seu custo. Os indicadores Claude (mediana aproximadamente
até 20 s e máximo abaixo de 25 s) são favoráveis nesta amostra, sem converter-se
em critério de aceite ou garantia sob R5.

## Diagnóstico separado de 300 segundos

Nodeid externo `diagnostic-code/test_diagnostic_300.py::test_openai_diagnostic_300`.
Importou fixtures originais e `worker_copy`, injetou `import openai` na cópia
própria e chamou `run_scoring(request_payload, timeout=300)`. Conferiu violação,
módulo proibido e origem carregada. Fontes e teste histórico permaneceram intactos.

| Medida | Segundos |
|---|---:|
| Sessão inteira, launcher monotônico | 24,991 |
| Setup pytest | 8,295 |
| Observação incluindo setup/teardown | 22,900 |
| Fase call pytest | 14,585 |
| run_scoring | 14,519 |
| Exchange | 14,505 |
| Wait do filho | 14,494 |
| Criação Popen (não bootstrap completo) | 0,009743 |
| CPU user/kernel do filho | 12,328 / 2,109 |

Executor PID 8768, scorer PID 1908, filho exit 0; diagnóstico PASS, sem timeout,
exceção funcional esperada `operational_boundary_violated`. O filho fez 6.295
leituras lógicas/71.058.972 bytes e 280.376 outras operações/19.670.376 bytes.
A escrita lógica de 180.765 bytes inclui comunicação de saída. Esses contadores
não identificam arquivo, I/O físico ou custo exclusivo de OneDrive/pycache.
O cache já fora removido por TemporaryDirectory ao retornar; ausência não é
evidência de I/O zero. Bootstrap, imports e inventário não foram medidos
separadamente, pois isso exigiria instrumentar o filho auditado. Uma conclusão
entre 31 e 300 s não satisfaria o contrato histórico de 30 s.

## Hipóteses H1–H3 e comparação ambiental

**H1 — contenção transitória:** os 361 samples das cinco rodadas mostram RAM
disponível entre 0,706 e 1,237 GB de 8,300 GB, fila de disco até 5 e CPU média
global 28,86%. No openai mais lento, CPU média durante scoring 47,74%, contra
22,52–24,58% nas outras quatro observações. Correlação descritiva duração/CPU,
centrando cada nodeid: 0,874. Amostra pequena, ordem/cache/primeira sessão
confundidos; não prova causalidade. Não há telemetria equivalente da falha R5
anterior, nem medidas de page faults/swap ou atribuição a processos específicos.

**H2 — OneDrive/I/O:** fontes/temporários já estavam fora; o purelib principal
estava dentro. O venv histórico BK-021 não existe mais. Encontrou-se o venv
externo `clarus-bk022-test-env`, usado somente em leitura, com mesmo Python/base
executável, versões das 59 distribuições e candidata de 533 arquivos. Não se
compararam independentemente todos os bytes instalados das dependências;
igualdade de versões não comprova identidade ambiental integral.

Uma execução adicional do mesmo diagnóstico depois das 30 e do diagnóstico
principal levou **17,980 s** fora contra **14,519 s** dentro. Wait 17,944 s,
criação Popen 0,019644 s, CPU user/kernel 14,172/2,484 s; violação correta.
CPU média do host foi 41,40% fora contra 23,47% no diagnóstico principal.
Não houve randomização/repetição alternada; não demonstrou ganho por localização
nem excluiu interferência do OneDrive. Disco é agregado, sem atribuição a
sincronização, antivírus ou paths. A comparação não aumenta o denominador 30.

O primeiro preflight externo parou antes de iniciar teste, comparando tuplas
em memória com listas JSON. O harness corrigiu só a comparação de metadados
para dicionários. Não houve retry de caso histórico ou alteração das 30 observações;
o evento foi registrado separadamente como ocorrência de preflight.

**H3 — fixtures/oráculos:** historical_snapshot usa Git archive do pin ff07f4b:
0,983–1,619 s de setup por sessão. golden_cases prepara todos os 32 cenários,
mesmo com dois selecionados: 6,484–7,878 s. Custos antes do wait não consomem
diretamente seu limite. Cada chamada cria scorer/temporário novos; cada negativo
cria worker próprio. Não se observou crescimento monotônico acumulado, mas isso
não prova ausência de todo estado externo. Caches de leitura podem aquecer,
inclusive pela conferência de fontes entre sessões; -B mantém compilação/import.
O scorer aplica perfil/auditoria, normaliza origens e constrói identidade antes
da classificação final de módulo proibido. Os custos individuais desses trechos
não foram isolados. Nenhuma fixture ou lógica histórica foi modificada.

## Skips, integridade e cleanup

A [matriz dos 66 skips](bk-023-p4-skips-review.md) inclui os **65 PASS BK-021 de
28/11/2026**, equivalência de conteúdo de 37 arquivos com b913b03, delta dos cinco
módulos produtivos e limites de aplicação. Distingue guards/catálogo estáveis,
integrações C23/C17/C18/C21/R5 interno C.2 potencialmente afetadas e symlink sem
execução histórica. Reexecução seletiva é decisão da coordenação, sem dispensa
automática. Nenhum dos 65 especializados ou symlink foi executado nesta etapa.

Os **340 arquivos de evidência D-14 anteriores**, incluindo índices raiz e parte
1, permanecem byte a byte iguais. Snapshots pré-parte-2 dos documentos estão
em history; índice próprio vincula resultados e sucessão, sem reescrever os
índices históricos. JUnit/JSON reais conservam resultados/nodeids, com somente
paths do perfil redigidos. Originais privados e hashes pré-redação foram preservados.

Todos os subprocessos próprios terminaram/reapados. A raiz exclusiva foi
arquivada em local-only/p4/d14/aditivo-ef02-part2/experiment-raw.zip:
**7.490 arquivos**, CRC e SHA individual verificados antes de remover a raiz.
SHA do ZIP: `a5c075813138d20fe6312c966835fbe84b280c82080ff3731fecd7be4ac9c466`.
Somente a raiz com ownership positivo foi removida. Candidata, ambos os venvs,
recursos históricos e outros worktrees foram preservados. Nenhum processo foi
encerrado ou serviço criado. Os scripts de medição estão publicados como texto
para revisão; não integram as fontes produtivas ou a candidata congelada.

## Decisões abertas

1. Claude Code: revisar seleção, observador, JUnit/JSON/brutos, integridade,
   estatísticas e limites das inferências. Parte 2 completa para revisão,
   sem parecer independente desta parte ainda.
2. Coordenação: decidir resolução EF02/suficiência da margem. O timeout R5 anterior
   de 30,2266716 s não foi invalidado; cinco PASS não provam comportamento global.
3. Deliberar gates das integrações PostgreSQL afetadas e symlink; não executar os
   65 por inferência nem atribuir BK-021 à árvore BK-023.
4. Futura R5 requer escopo autorizado, preflight/identidade/recursos novos e hashes.
   Esta etapa não a executou nem concede aceite global.
5. EF04 conserva a limitação causal anterior. EF06 conserva os 128 focais da parte
   1. R1–R4/S-52 conservam provas anteriores, sem reatribuição à candidata atual.
6. GitHub Actions/publicação pendentes de autorização separada. Não criar commits,
   push ou PR, nem declarar BK-023 encerrado.

## Artefatos para revisão

- [Seleção/coleta](bk-023-evidence/p4-d14/aditivo-ef02-part2/collection-confirmation.json)
- [Fontes](bk-023-evidence/p4-d14/aditivo-ef02-part2/source-sha256.json)
- [Ambiente principal](bk-023-evidence/p4-d14/aditivo-ef02-part2/environment.json)
- [Estatísticas](bk-023-evidence/p4-d14/aditivo-ef02-part2/statistics.json)
- [30 observações JSON](bk-023-evidence/p4-d14/aditivo-ef02-part2/observations.json)
- [30 observações CSV](bk-023-evidence/p4-d14/aditivo-ef02-part2/observations.csv)
- [Diagnóstico principal](bk-023-evidence/p4-d14/aditivo-ef02-part2/diagnostic-300-summary.json)
- [JUnit diagnóstico](bk-023-evidence/p4-d14/aditivo-ef02-part2/diagnostic-300/pytest.xml)
- [Ambiente externo](bk-023-evidence/p4-d14/aditivo-ef02-part2/outside-environment.json)
- [Comparação externa](bk-023-evidence/p4-d14/aditivo-ef02-part2/outside-comparison-summary.json)
- [Telemetria consolidada](bk-023-evidence/p4-d14/aditivo-ef02-part2/host-analysis.json)
- [Fixtures](bk-023-evidence/p4-d14/aditivo-ef02-part2/fixture-timings.json)
- [Delta BK-021](bk-023-evidence/p4-d14/aditivo-ef02-part2/bk021-applicability.json)
- [Diff produtivo](bk-023-evidence/p4-d14/aditivo-ef02-part2/bk021-to-bk023-production.diff)
- [Observador completo](bk-023-evidence/p4-d14/aditivo-ef02-part2/instrumentation/observer_plugin.py.txt)
- [Integridade/cleanup](bk-023-evidence/p4-d14/aditivo-ef02-part2/integrity-and-cleanup.json)
- [Índice SHA próprio](bk-023-evidence/p4-d14/aditivo-ef02-part2/sha256.json)

[Checkpoint operacional](bk-023-p4-ef02-resumption-checkpoint.md).


## Complemento F2/F3/F4 — revisão independente e autorização final local

Parecer informado na instrução atual: **D-14 ADDENDUM PART 2 APPROVED WITH
DOCUMENTED LIMITATIONS**. A comparação dos seis casos com as medianas pytest/call
controladas mostra degradação generalizada nas três R5, não só openai. R5a foi
interrompida propositalmente; R5b teve INTERNALERROR; só R5c foi completa vermelha.
As tabelas não transformam essas rodadas parciais em globais concluídas.

| Caso | R5a parcial | R5b parcial | R5c completa vermelha |
|---|---|---|---|
| test_prohibited_module_is_detected[openai] | 30.12 s / ≥2.04× | 17.74 s / 1.20× | 30.23 s / ≥2.05× |
| test_prohibited_module_is_detected[django] | 10.71 s / 1.60× | 9.57 s / 1.43× | 16.06 s / 2.41× |
| test_prohibited_module_is_detected[psycopg] | 19.25 s / 1.95× | 12.45 s / 1.26× | 20.61 s / 2.08× |
| test_prohibited_module_is_detected[django.db.models] | 21.62 s / 1.88× | 14.61 s / 1.27× | 24.98 s / 2.17× |
| test_golden_complete_evaluation[G-01] | 23.77 s / 2.44× | 12.31 s / 1.27× | 12.45 s / 1.28× |
| test_golden_complete_evaluation[G-05] | 20.15 s / 2.20× | 12.84 s / 1.40× | 17.28 s / 1.88× |

Fatores observados aproximadamente 1,2×–2,4×. Openai teve timeout em duas das
três tentativas globais; os fatores desses timeouts são limites inferiores.
Django.db.models chegou a **24,9816154 s** na R5c, próximo de 83% do limite.
As 30 observações controladas passaram, openai com mediana run_scoring 14,67 s
e máximo 19,45 s; isso não demonstra o contrato sob carga de R5.

A razão CPU user+kernel / wait decorrido dos 30 scorers ficou em
**0.918–1.002**, aproximadamente 0,92–1,00: trabalho
predominantemente em CPU na amostra. Não refuta bloqueio de I/O nas condições
históricas sem telemetria. A lentidão também nos goldens enfraquece uma causa
exclusiva de openai/fixtures e fortalece H1 como hipótese, sem prova causal.
A RAM disponível de 0,7–1,2 GB em 8,3 GB torna pressão de memória/paginação
plausível; não foram medidas naquelas R5. O venv/purelib histórico não foi
diretamente registrado, portanto sua igualdade é inferida, não comprovada.

[Comparação nominal e recálculo](bk-023-evidence/p4-d14/final-local-validation/EF02-historical-comparison.json).
Nova R5 só está autorizada com memória disponível ≥2,5 GB, CPU média ≤15% em
aproximadamente 60 s e telemetria passiva essencial. Qualquer EF02 acima de
24 s gerará alerta, preservando PASS/FAIL original e exigindo decisão de risco.
Nenhuma correção causal EF02, aumento do timeout ou aceite automático é declarado.
