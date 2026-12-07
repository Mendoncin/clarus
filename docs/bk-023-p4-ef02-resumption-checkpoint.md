# BK-023 P4 — checkpoint EF02 após validação final local bloqueada

**Validação final local D-14 — PARTIAL / COORDINATION REQUIRED:** F1/F2/F5
tratados; 65/65 especializados e symlink Linux 1/1 PASS. R1 final: 86 pytest +
224 JS + verificador PASS, 533 fontes conferidas. R5 não iniciada: em 60 s,
memória disponível 0,801–1,318 GB e CPU média 28,42%, fora dos gates ≥2,5 GB/≤15%.
Recursos novos descartados por ID; candidata preservada. Aguardar nova decisão
expressa da coordenação. CI hospedada e revisão independente final pendentes.

[relatório final local](bk-023-p4-d14-final-local-validation-report.md) · [Checkpoint atual](bk-023-p4-d14-final-local-validation-checkpoint.md).

## Registro anterior — estado histórico, supersedido acima

**BK-023 D-14 ADDENDUM PART 2 COMPLETE — EF02 DIAGNOSTIC REVIEW PENDING**

As 30 observações terminaram: **30 PASS, zero FAIL/ERROR/timeout/skip**, mantendo
30 segundos. Diagnóstico separado openai com limite 300: 14,519 s e violação
correta; comparação externa adicional: 17,980 s e violação correta. Nenhuma R5
global ou teste PostgreSQL especializado executado. A causa do timeout R5
anterior não foi demonstrada. BK-023 permanece aberto.

## Recuperação somente de leitura e estado atual

1. Com `GIT_OPTIONAL_LOCKS=0`, conferir `git.exe rev-parse HEAD`,
   `git.exe branch --show-current`, `git.exe diff --cached --name-only` e
   `git.exe status --short`: HEAD esperado
   `e6a0d5d0627d576fb1036f5071ec79b73a79cda1`, branch
   `feat/bk-023-systemic-tests`, staging vazio, onze commits P1–P3 intactos.
   Os mesmos 17 arquivos rastreados modificados após a parte 1 foram preservados.
2. Ler o [relatório específico](bk-023-p4-ef02-diagnostic-report.md), a
   [matriz dos skips](bk-023-p4-skips-review.md), o relatório principal/seção 25
   e o [índice novo](bk-023-evidence/p4-d14/aditivo-ef02-part2/sha256.json).
   Validar os hashes. Nos índices antigos, resolver documentos para as versões
   históricas indicadas em `document-succession.json`; não reescrever índices.
3. Recuperar caminhos de `local-only/p4/d14/aditivo-ef06/candidate.json` e
   `local-only/p4/d14/aditivo-ef02-part2/state.json`, sob a raiz de evidências.
   **Não executar controladores para consultar estado.** Conferir novamente
   fontes/ambiente e processos Windows/WSL antes de qualquer execução futura.
4. Mesma candidata LF preservada:
   `%LOCALAPPDATA%\Temp\clarus-bk023-source-0558e23bfd9442c988a034f05cd80f3a`.
   Os 533 hashes conferem com o worktree normalizado LF. SHA do mapa público
   `aditivo-ef02-part2/source-sha256.json`:
   `9bded07263cc91fa654c32bb7a4436bf7f9b6c5d2209c7a1ac404ebbeedc8a17`.
   Import EF06 corrigido preservado; caminhos longos Windows, evitando alias 8.3.
5. Ambiente principal: Python 3.13.15/Windows 11 AMD64, venv/purelib no OneDrive,
   base e temporários fora. Comparação externa: venv BK-022 existente fora, usado
   em leitura, mesmo Python/base e versões das 59 distribuições; não há prova
   de bytes instalados integralmente iguais ou A/B repetido/randomizado.

## Evidências, cleanup e próxima decisão

- `selection-and-protocol.json` e `collection-confirmation.json` identificam os
  seis nodeids, goldens G-01/G-05 e ordens. `observations.json`/CSV,
  `statistics.json`, `round-1` a `round-5` guardam 30 identidades e JUnit/JSON reais.
  Os dois diagnósticos ficam separados; coleta não conta como execução.
- H1 tem correlação descritiva com carga, sem causalidade; H2 não isolou efeito
  de localização; H3 mediu fixtures sem modificá-las. Ver limites no relatório.
- Os 340 arquivos anteriores e índices D-14/parte 1 permanecem byte a byte iguais.
  Os cinco documentos pré-parte-2 estão em `aditivo-ef02-part2/history/`.
- Subprocessos próprios terminaram; nenhum PostgreSQL/Redis criado ou processo
  alheio encerrado. Raiz temporária exclusiva arquivada/CRC e SHA conferidos/removida:
  ZIP privado `local-only/p4/d14/aditivo-ef02-part2/experiment-raw.zip`, 7.490 arquivos,
  SHA `a5c075813138d20fe6312c966835fbe84b280c82080ff3731fecd7be4ac9c466`.
  Candidata/venvs/recursos históricos preservados. Não reutilizar a raiz removida.
- **Claude Code:** revisão independente da parte 2, incluindo protocolo, observador,
  JUnit/JSON/SHA, dados brutos e inferências limitadas. Parte 1 já aprovada com
  limitações conforme coordenação; não refazer seus 128 focais.
- **Coordenação:** decidir resolução EF02 e suficiência da margem. Não repetir
  os 30 nem alterar timeout/asserts por inferência. Nova latência perto do limite
  requer decisão formal. Deliberar gates seletivos C23/C17/C18/C21/R5 interno C.2
  e symlink; os 65 PASS BK-021 não são execução BK-023 nem dispensa automática.
- R1–R4/S-52 mantêm provas anteriores. R5 histórica conserva 5.102 passed,
  2 failed, 66 skipped, 0 errors/not_run e 60 deselected. EF04 conserva a limitação
  causal anterior. Nenhuma global nova, commit ou publicação nesta etapa.
- Futura R5, publicação e GitHub Actions hospedado requerem decisões/autorizações
  próprias. Proibidos commit/push/PR/merge/rebase/amend/reset destrutivo/clean,
  operações em outros worktrees e declaração de encerramento BK-023.

## Registro histórico da parte 1 — supersedido pelo estado acima

O texto abaixo preserva o ponto de parada anterior; suas proibições de iniciar
EF02 descrevem aquele escopo, substituído pela autorização explícita da parte 2.

**Primeira parte concluída; parar antes de EF02. BK-023 permanece aberto.**
Esta sessão executou somente os focais EF06/BK-022/BK-023. Não executou os 30
EF02, o diagnóstico de 300 segundos nem R5 global. Para iniciar a próxima fase,
aguardar instrução que a ative e observar o escopo completo do aditivo aprovado.

## Estado Git e alteração autorizada

- Worktree `clarus-bk023`; branch `feat/bk-023-systemic-tests`.
- HEAD `e6a0d5d0627d576fb1036f5071ec79b73a79cda1`; onze commits P1–P3 preservados;
  staging vazio. Não criar commit/push/PR/merge/rebase/amend nem alterar outros worktrees.
- Única mudança de código desta parte: em `backend/tests/test_evaluation_phase_ef06_sut.py`,
  `from . import bk022_capture_contract as current` passou a importar
  `bk023_capture_contract`. Asserções, pins, contratos e demais bytes/EOL do arquivo
  foram preservados. Nenhuma alteração EF02 ou produtiva foi feita.
- O SHA bruto atual desse arquivo no worktree é
  `8de9e8ae13357eaacbda72a7b4a0f044e78d4d7bc4d1620939f346f3597db29c`.
  O SHA canônico LF da candidata é
  `7458a3e43a6993f5a2c183141e98d7638ccbff1c122f09a4e71a9e94e94b0e2c`.

## Candidata que deve ser recuperada

Nova cópia canônica LF, fora do OneDrive:
`%LOCALAPPDATA%\Temp\clarus-bk023-source-0558e23bfd9442c988a034f05cd80f3a`.
O nome é um identificador de cópia de fontes, não um banco nem credencial.

A autoridade local de caminho/ambiente é o arquivo ignorado
`docs/bk-023-evidence/local-only/p4/d14/aditivo-ef06/candidate.json`:

- `candidate_path_resolved`: usar o caminho longo canônico Windows. Não reutilizar
  o alias 8.3 de `candidate_path` como `rootdir` do pytest.
- `python_executable`: intérprete Windows usado nos focais, do venv existente,
  somente lido. Python 3.13.15/Unicode 15.1 no ambiente da rodada anterior;
  confirmar versões na retomada, sem instalar/atualizar dependências por inferência.
- `source_sha256`: mapa dos 533 arquivos; conferir todos antes de usar a candidata.
- `selected_files`: os cinco módulos focais já executados; não é a seleção EF02.
- `corrected_focal_exit_code=0` e `source_frozen_after_corrected_focal=true`.
- `focal_temporary_archived_and_removed=true`: o diretório externo dos focais foi
  arquivado/removido. A candidata e os resultados privados permanecem para revisão.

[Mapa público da candidata](bk-023-evidence/p4-d14/aditivo-ef06/candidate-proof.json):
532 hashes iguais aos da candidata `resumption-final` da R5 anterior; apenas o
arquivo EF06 acima difere. Não editar nem reutilizar a candidata anterior como
se ela incorporasse essa correção. R1–R4 e a R5 anteriores continuam históricos,
com seus próprios mapas; não foram repetidos sobre esta candidata.

## Focais encerrados — não repetir indiscriminadamente

| Módulo | Passed |
|---|---:|
| `test_evaluation_phase_ef06_sut.py` | 61 |
| `test_evaluation_phase_ef06.py` | 31 |
| `test_evaluation_phase_ef06_mutations.py` | 9 |
| `test_bk022_capture_contract.py` | 26 |
| `test_bk023_capture_contract.py` | 1 |
| **Total** | **128** |

Exit 0, zero failed/errors/skips/deselected/not_run; 128 pares JUnit únicos e
nodeids com módulo. Os guards de seleção permitiram somente esses cinco arquivos
sem marcadores/fixtures de banco; nenhum PostgreSQL/Redis foi provisionado.
O conftest conservou o bloqueio de clientes SDK reais e pytest-django manteve o
bloqueio de DB para testes não autorizados a usá-lo.

A primeira tentativa focal, preservada em `aditivo-ef06/focal/`, teve 127 passed
+ 1 failed: o controlador escolheu `basetemp` dentro da candidata e o writer
recusou corretamente `Unsafe comparison destination`. Também havia identidades
com caminho 8.3 fora do rootdir. A correção foi só no controlador: caminho longo e
raiz externa própria, sem modificar código/asserts/pins. A mesma seleção foi
reexecutada uma vez em `focal-final/`, 128/128 verdes.

[Resumo final](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/summary.json) ·
[JSON](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/pytest/pytest-results.json) ·
[JUnit](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/pytest/pytest.xml).

## EF02 — estado e instruções da próxima fase

O finding pendente é o da **R5 anterior**:
`backend/tests/test_evaluation_phase_ef02.py::test_prohibited_module_is_detected[openai]`.
A call levou 30,2266716 s e recebeu `timeout` em vez de
`operational_boundary_violated`. A causa da latência não foi comprovada.
As 12 mutações EF02 passaram naquela global; o finding de plugin Django ausente
é distinto desse timeout. Não reabrir a correção de plugin como causa presumida.

O pedido atual menciona uma seleção de 30 EF02 e um diagnóstico de 300 segundos,
mas **não enumera os 30 nodeids/repetições nem transcreve o protocolo do diagnóstico**.
Não selecionar arbitrariamente 30 casos, não tratar como 30 repetições do mesmo
caso e não substituir por todo o módulo. Recuperar o texto/lista exatos do aditivo
aprovado na ativação da fase. Esse dado é uma pendência da retomada, não foi
necessário para executar a parte 1.

Sequência obrigatória para a retomada, quando ativada:

1. Ler este checkpoint, o relatório e os resumos/hash da candidata. Confirmar
   Git/HEAD/staging e processos Windows/WSL. Não lançar outra suíte se houver um
   executor próprio ativo. Não matar Chrome/PostgreSQL/Node sem ownership positivo.
2. Carregar `candidate.json`, usar `candidate_path_resolved`, conferir o mapa
   completo de 533 hashes contra a candidata e os arquivos de código do worktree.
   Comparar EOL apenas para comprovar equivalência do checkout; não normalizar
   entradas produtivas no runtime nem alterar pins. Se houver delta não explicado,
   parar e classificar antes de atribuir novas evidências.
3. Materializar a lista/protocolo aprovados em um manifesto novo e explícito,
   contendo exatamente a população de 30 prevista, ordem e identidade das fontes.
   Sem essa lista/critério, a fase EF02 fica sem comando de execução autorizado
   e não deve ser iniciada por suposição.
4. Usar o intérprete registrado, `PYTHONPATH=<candidata>\backend`, bytecode
   desativado e plugin Django explícito. Com autoload fechado, não perder o plugin
   nos subprocessos pytest que a seleção aprovada efetivamente utilize. Não usar
   `.env`, credenciais/serviços reais ou os manifests descartados de R5.
5. Criar raiz temporária externa própria, com owner/containment; nunca `basetemp`
   dentro da candidata, repositório ou media. Criar diretórios novos de evidência,
   recusando sobrescrita. Registrar comando, ambiente, seleção, exit, duração
   monotônica, JUnit/JSON brutos privados, versões sanitizadas e SHA.
6. Executar apenas a seleção EF02 explicitamente ativada. O timeout produtivo
   de scoring continua **30 segundos**, com asserções e classificação preservadas.
   O diagnóstico de 300 segundos é etapa separada: aplicar somente ao executor e
   protocolo diagnósticos previstos no aditivo; não presumir autorização para
   transformar 300 s em limite produtivo ou em condição de PASS do teste de 30 s.
7. Comparar observações com o oráculo/expectativas originais, separar deadline,
   erro de setup, falha de asserção e resultado do diagnóstico. Um focal/diagnóstico
   verde não converte a R5 histórica vermelha em verde. Não criar skip/xfail,
   relaxar asserção, alterar produção ou repetir global para fabricar sucesso.
8. Ao terminar a fase autorizada, conferir fontes antes/depois e processos,
   arquivar/remover somente recursos próprios comprovados e produzir novo
   checkpoint. R5 global permanece uma etapa separada: só após ativação própria,
   com recursos/gates novos, B1→B2→B3, R1 da mesma fonte, seleção e cleanup prévios.

Preparação PowerShell **somente de leitura de estado/mapa**, a partir do worktree:

```powershell
$workspace = (Get-Location).Path
$metadataFile = Join-Path $workspace 'docs\bk-023-evidence\local-only\p4\d14\aditivo-ef06\candidate.json'
$candidateMetadata = Get-Content -Raw $metadataFile | ConvertFrom-Json
$candidateRoot = $candidateMetadata.candidate_path_resolved
$pythonExecutable = $candidateMetadata.python_executable
$env:PYTHONPATH = Join-Path $candidateRoot 'backend'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
Set-Location $candidateRoot
$verifyScript = Join-Path $workspace 'docs\bk-023-evidence\local-only\p4\d14\aditivo-ef06\verify_candidate.py'
& $pythonExecutable -B $verifyScript $metadataFile
```

Não há comando EF02/diagnóstico/global neste checkpoint: falta a seleção/protocolo
transcritos para preencher com precisão a próxima etapa autorizada. Os scripts
`run_focal.py`/`run_focal_corrected.py` são controladores históricos desta parte,
não comandos a repetir ou launchers da próxima fase.

## Recursos, evidências e decisões preservadas

Os nove contêineres históricos e recursos de outros worktrees não foram alterados.
Os sete diretórios/nove contêineres próprios da rodada anterior já tinham sido
removidos. Nenhum manifesto anterior descartado pode ser reutilizado. A cópia
anterior `source-fe185e9b8f99408cb57afa0bb02f196a`, os brutos e o suplemento de
identidades R5 foram preservados. A R5 completa anterior continua sendo:
5.102 passed, 2 failed, 66 skipped, 0 errors, 0 not_run, 60 deselected, exit 1.

Os 66 skips mantêm as razões originais, com requisitos/lacunas/condições em
[bk-023-p4-skips-review.md](bk-023-p4-skips-review.md). Não foi inferida dispensa de
cobertura. Pendências: execução da fase EF02 quando ativada, causalidade histórica
EF04, deliberação de cobertura dos laboratórios/symlink, revisão Claude Code e
GitHub Actions após autorização de publicação. Nenhum aceite/encerramento é emitido.

O índice D-14 anterior e todos os seus artefatos permanecem intactos. Seus hashes
de documentos referem-se às versões anteriores, agora também preservadas em
`aditivo-ef06/history/`. O índice corrente desta parte é
[aditivo-ef06/sha256.json](bk-023-evidence/p4-d14/aditivo-ef06/sha256.json).
