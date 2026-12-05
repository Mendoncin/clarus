# BK-023 P4 — perfis e evidências

**Validação final local D-14 — PARTIAL / COORDINATION REQUIRED:** F1/F2/F5
tratados; 65/65 especializados e symlink Linux 1/1 PASS. R1 final: 86 pytest +
224 JS + verificador PASS, 533 fontes conferidas. R5 não iniciada: em 60 s,
memória disponível 0,801–1,318 GB e CPU média 28,42%, fora dos gates ≥2,5 GB/≤15%.
Recursos novos descartados por ID; candidata preservada. Aguardar nova decisão
expressa da coordenação. CI hospedada e revisão independente final pendentes.

A autorização atual permitia uma R5 condicionada; a recusa ambiental exige nova
decisão expressa antes de retomá-la. Os comandos históricos abaixo não constituem
ordem de execução. Consultar o [relatório final local](bk-023-p4-d14-final-local-validation-report.md) e seu checkpoint.

## Procedimentos e registros anteriores

**Estado após aditivo D-14 parte 2:** diagnóstico EF02 concluído (30/30 históricos
PASS e diagnósticos separados); revisão independente e decisões da coordenação
pendentes. Este escopo não autoriza executar novamente R5 ou os 65 PostgreSQL.
Os comandos abaixo descrevem procedimentos gerais para fases autorizadas.
[Relatório EF02](bk-023-p4-ef02-diagnostic-report.md) ·
[Checkpoint atual](bk-023-p4-ef02-resumption-checkpoint.md).

Atualização D-14/A–D: executar sobre o candidato do worktree `clarus-bk023`, ou sua cópia LF isolada comprovadamente equivalente, serialmente por manifesto. Não criar commits no worktree. A [preparação P1](bk-023-p1-runbook.txt) continua sendo a autoridade local de criação/identificação/descarte: dupla nova com labels próprios, tmpfs, portas loopback, sentinela Redis DB2, cluster PostgreSQL identificado e mídia temporária com owner. Não reutilizar os contêineres históricos ou ponteiros de manifestos já descartados. A versão anterior deste runbook está preservada no [registro de sucessão documental](bk-023-evidence/p4-d14/history/document-succession.json).

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) backend
python -m tests.run_systemic --profile R1 --output docs/bk-023-evidence/p4/<nova-execucao-r1>
python -m tests.run_systemic --profile R2 --manifest $manifest --output docs/bk-023-evidence/p4/<nova-execucao-r2>
python -m tests.run_systemic --profile R3 --manifest $manifest --output docs/bk-023-evidence/p4/<nova-execucao-r3>
python -m tests.run_systemic --profile R3 --manifest $manifest --reverse --output docs/bk-023-evidence/p4/<nova-execucao-invertida>
python -m tests.run_systemic --profile R4 --manifest $manifest --output docs/bk-023-evidence/p4/<nova-execucao-r4>
# R5 exige manifesto exclusivo, somente depois dos gates B1/B2/B3 descritos abaixo.
python -m tests.run_systemic --profile R5 --manifest $manifestR5 --output docs/bk-023-evidence/p4-d14/<nova-execucao-r5>
```

Cada destino deve ser novo: o runner recusa sobreposição. `--describe --profile Rn --output <destino>` imprime a seleção sem executar. Os manifestos de seleção estão em `backend/tests/systemic_profiles.py`; o JSON de execução contém também os nodeids efetivamente coletados e a ordem executada. Não usar `-n`/xdist. A inversão troca tanto as fases R3 quanto a ordem real dos itens depois dos demais hooks de coleta.

| Perfil | Dependências e seleção |
|---|---|
| R1 | Python/dependências do repositório, Git e Node; nenhum PostgreSQL, Redis, Docker ou Chrome requerido. Executor principal sem conftest/plugin Django; um controle isolado carrega plugin Django com settings mínimas, sem DB. Contratos/guardas, calendário, fonte histórica/sucessor BK-023 e todos `*.test.mjs` |
| R2 | Somente PostgreSQL/pgvector descartável. Projeta manifesto `pg-only`, sem conectar/autorizar a porta Redis; settings históricos memory/eager. Provider/auth, SQL antes do LIMIT, locks, fencing/swap, fontes, Feedback, v5 e F08 |
| R3 | PostgreSQL/pgvector + Redis DB0/DB1/DB2 e workers reais. 43 cenários P1/P2/T10, depois quatro integrações históricas. S-02 é explicitamente eager; a fase histórica permite seus próprios perfis, sem substituir os workers reais da fase sistêmica |
| R4 | Chrome/CDP + Node + PostgreSQL/pgvector + Redis/worker do pipeline. Widget, Feedback com ativação CDP real e Panel com fixture UTC elegível; depois S-10/S-11. Asserções funcionais preservadas; tentativas anteriores vermelhas permanecem históricas |
| R5 | Execução global única, `not integration`, com C01 original explicitamente deselected e propriedade preservada pelo adaptador 1:1. Exige manifesto `r5-f07`, novo cluster próprio, banco base `clarus_f07_bk023`, banco de teste exato, B1/B2/B3 e orçamento externo de 10.800 s. Nunca executar o C01 original nem operar seu alvo histórico |

As quatro integrações históricas são: `test_jobs_integration::test_redis_worker_execution_and_failure`, `test_security_cache_integration::test_redis_institution_bucket_shared_between_processes`, `test_observability_foundation::test_A06_B06_cross_process_redis_worker` e `test_observability_x01::test_X01_request_id_only_real_redis_worker`. As três últimas são chamadas por adaptadores mínimos que preservam seus corpos; o worker de correlação recebe o mesmo bloqueio de rede/fake antes do bootstrap e desativa o controle remoto que o contrato não exercita. Broker/cache são derivados do manifesto comprovado e validados antes da seleção; ausência não produz skip silencioso.

O runner antigo sem `--profile` continua disponível. `--evidence-dir` acrescenta os relatórios reais de pytest/JUnit; `--reverse` exige evidência da ordem. `--regression --native-settings` é obrigatório para manifestos somente PostgreSQL. `--allow-historical-skips` serve à coleta global histórica; os perfis R3/R4 não o utilizam.

## CI

`bk023-systemic.yml`: push → R1; pull_request → R1/R2/R3. Ubuntu 24.04, Python 3.13, Node 24.14.0 para R1. Requirements existentes com pins exatos e transporte aprovado Kombu 5.6.2/redis-py 6.4.0. Imagens de serviços fixadas por SHA-256 aos mesmos artefatos disponíveis localmente. Service containers têm tmpfs, publicação somente loopback, labels por run/attempt/job e ciclo de vida exclusivo do job. Permissão `contents: read`.

`python -m tests.systemic_ci --job r2|r3 --pg-id <ID do job> [--redis-id <ID do job>] --output <ponteiro privado>` valida IDs imutáveis, imagem, label, contexto do job, rede privada com membros exatos, tmpfs e portas antes de conectar. Só então estabelece identidades de PG/Redis e sentinela. O manifesto permanece em raiz temporária privada; upload contém apenas a pasta de evidências sanitizadas. O preflight é reexecutado nas fronteiras de DB/cache/worker. Não há limpeza ampla do host; a plataforma descarta seus serviços.

O workflow histórico de fontes recebeu somente o argumento `--current bk023`, autorizado pela D-14/C. O default do verificador e os pins históricos permanecem intactos. R4/R5 não são jobs CI. Sem push autorizado, execução GitHub Actions permanece não verificada, mesmo quando YAML, comandos e paridade local passam.

## R5 — ordem de segurança e candidato LF

1. Criar cópia isolada do candidato com bytes canônicos do Git e overlay somente das alterações de testes/workflow. Um clone local novo com `core.autocrlf=false`, sem hardlinks, permite obter os blobs históricos LF sem alterar o worktree. Aplicar somente o diff autorizado e copiar os testes novos com LF. Não copiar `.env`, manifests privados ou credenciais. Conferir o mapa completo de fontes com a [prova da cópia local](bk-023-evidence/p4-d14/local-candidate-source-proof.json). A igualdade é estática; registrar separadamente a localização/ambiente de cada execução.
2. Executar R1. Provisionar PostgreSQL próprio com banco normal `bk023` e manifesto `pg-only`; executar `test_systemic_c01_validation.py` pelo runner com `--regression --native-settings --evidence-dir`, sem `--default-marker`. Os três casos reais B1 e os 14 controles negativos devem passar antes de habilitar F07. Atestar fontes, resultado, SHA-256 e serviço no gate B1 da cópia de execução. Nunca copiar uma atestação antiga como prova de uma nova validação.
3. Somente então criar outro cluster PostgreSQL descartável próprio. Confirmar ID, labels/imagem/tmpfs/porta, cluster, usuário e privilégios; criar o banco base exato `clarus_f07_bk023` somente nesse recurso. Manifesto `r5-f07` deve apontar o SHA-256 do gate B1 comprovado. A identidade F07 não é aceita nos outros perfis.
4. Executar focal C01 adaptado + workers F07 históricos guardados; publicar gate B2 e resultados reais. O adaptador fica opt-in fora da seleção R5. Não selecionar o original junto com o adaptado para executar a mesma propriedade duas vezes.
5. R5 coleta a suíte completa, registra exclusões e exige o original ausente/adaptado presente exatamente uma vez, R1 verde da mesma fonte, B2, inventário de riscos, banco de teste/clone inicialmente ausentes e entrada Unicode com digest fixado. Não usar a contagem coletada como execução.
6. Executar um único pytest global, preferencialmente sem outros jobs pesados simultâneos. R5 transmite explicitamente o plugin Django aos subprocessos pytest, conservando autoload geral desabilitado. O watchdog governa apenas sua árvore de processos. Timeout conserva o resultado incompleto/vermelho. Cleanup externo verifica workers antes dos DROP dos bancos próprios exatos.

O worktree Windows observado contém o JSON Unicode fixado com CRLF. O pin produtivo e o blob Git são LF. Não editar o arquivo produtivo ou o pin para satisfazer o teste. O preflight R5 recusa essa entrada divergente; usar a cópia LF comprovada. A fixture sintética do controle de integridade é independente do EOL do checkout. A cópia final fora do OneDrive conserva os mesmos 533 digests da árvore LF de R1–R4; não é outro worktree registrado nem prova de execução hospedada.

Os gates em `p4-d14/` descrevem esta rodada. Nova execução requer recursos e atestações novos em uma cópia própria, preservando os resultados anteriores. Os launchers auxiliares ignorados desta sessão não constituem interface pública de provisionamento. Consultar o [relatório D-14](bk-023-p4-remediation-report.md) para resultados, limitações, seleção final e cleanup; não reutilizar os ponteiros descartados.

## Evidências, falhas e descarte

`summary.json` identifica perfil/run/HEAD, versões, serviços usados, seleção, contagens, exit, duração, cleanup e hashes relativos. `source-sha256.json` registra o código efetivo; HEAD isoladamente não identifica alterações sem commit. Relatórios pytest incluem fases, nodeids e exceção efetivamente levantada. JUnit vem dos executores; para comandos e smokes, o adaptador representa cada resultado observado. O Widget histórico é um cenário PASS agregado, conforme seu próprio executor; não se inventa decomposição em dezenas de testes.

Os totais são por seleção: não somar perfis sobrepostos como testes únicos. `not_run` distingue itens apenas coletados de testes executados. Skips/deselections históricos ficam explícitos. Preflight/cleanup falhos geram erro do perfil e exit 3. Falha de teste retém o exit do executor. R3 interrompe na primeira fase vermelha, preserva evidência e não repete automaticamente.

Logs operacionais, XML originais, manifestos/senhas sintéticas e traces ficam em `docs/bk-023-evidence/local-only/p4/` ou na raiz temporária própria. Somente cópias sanitizadas entram na pasta publicável. Os hashes de `summary.json` são feitos por índice externo; ele não contém seu próprio hash. Os hashes de outros artefatos não incluem esse índice para evitar ciclos.

No fim de cada perfil com serviços: revalidar identidade, conferir os PIDs registrados contra os módulos de worker e processos vivos, zero unacked/unacked_index/chaves de broker/cache, banco de teste ausente e mídia vazia. Serviços são mantidos entre as três execuções S-52; o caller continua responsável pelo descarte final conforme P1. Antes de remover cada contêiner, revalidar seu ID/labels/imagem/tmpfs/porta. Não usar prune, flush genérico, drop de banco compartilhado ou encerramento de PID alheio.

## Sensibilidade

```powershell
python -m tests.run_systemic_mutations --manifest $manifest --package P1 --evidence-root docs/bk-023-evidence/p4/<muta-p1>
python -m tests.run_systemic_mutations --manifest $manifest --package Remediation --evidence-root docs/bk-023-evidence/p4/<muta-observabilidade>
python -m tests.run_systemic_browser_mutations --manifest $manifest --evidence-root docs/bk-023-evidence/p4/<muta-p3>
```

`--evidence-root` separa evidência P4 dos resultados históricos P1/P2/P3. Cada cópia descartável registra hashes original/mutante/restaurado e confere o worktree legítimo. Detecção Python exige a exceção `AssertionError` efetivamente levantada na fase call e zero erros de setup. Browser exige exceção/check estruturado realmente exercitado; aparição de marcador no código impresso não satisfaz o critério. Deadline de condição observada é identificado separadamente de AssertionError. Restauração exige o mesmo teste verde. A sensibilidade só vale para essa matriz, sem promessa geral de cobertura.


## Conferência da retomada D-14

A entrega local mais recente está em `bk-023-evidence/p4-d14/resumption-final/`.
Consultar o relatório de remediação antes de reutilizar qualquer ponteiro: sete
raízes e nove contêineres D-14 foram descartados; nova execução exige recursos e
gates novos. A global final foi completa e vermelha, sem repetição automática.

Para rastrear casos R5, usar os originais privados e/ou o suplemento
`r5-final-candidate/identity-preserving/`. A cópia pública original do runner foi
preservada e tem colisões de nomes quando parâmetros de caminho são sanitizados.
O suplemento mantém casos/outcomes e acrescenta hash do nodeid bruto somente nas
colisões; os metadados vinculam os hashes dos XML/JSON reais. Não confundir esse
empacotamento com uma nova execução nem interpretar `complete` isoladamente como
suíte completa: conferir exit, watchdog, seleção, not_run e eventuais INTERNALERROR.


## Aditivo D-14 — estado após a primeira parte

Somente o import corrente EF06 foi corrigido para BK-023. Os cinco módulos focais
EF06/BK-022/BK-023 passaram 128/128 em candidata nova LF, sem serviços. Não repetir
R1–R5 como consequência automática desse focal. A R5 `resumption-final` e seus
resultados continuam históricos, anteriores à troca do import.

Usar o [checkpoint EF02](bk-023-p4-ef02-resumption-checkpoint.md) para recuperar
candidata, mapas, intérprete e limites. Os 30 EF02, o diagnóstico de 300 segundos
e R5 global não foram executados nesta parte; aguardam suas respectivas ativações.
A [matriz dos 66 skips](bk-023-p4-skips-review.md) documenta requisitos, provas
parciais e lacunas sem conceder dispensa. O índice corrente desta parte é
[aditivo-ef06/sha256.json](bk-023-evidence/p4-d14/aditivo-ef06/sha256.json);
o índice D-14 anterior conserva seus hashes e os documentos correspondentes foram
preservados em `aditivo-ef06/history/`.
