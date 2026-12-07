# BK-023 P4 — remediação autorizada D-14/A–D

**Validação final local D-14 — PARTIAL / COORDINATION REQUIRED:** F1/F2/F5
tratados; 65/65 especializados e symlink Linux 1/1 PASS. R1 final: 86 pytest +
224 JS + verificador PASS, 533 fontes conferidas. R5 não iniciada: em 60 s,
memória disponível 0,801–1,318 GB e CPU média 28,42%, fora dos gates ≥2,5 GB/≤15%.
Recursos novos descartados por ID; candidata preservada. Aguardar nova decisão
expressa da coordenação. CI hospedada e revisão independente final pendentes.

[relatório final local](bk-023-p4-d14-final-local-validation-report.md) · [Checkpoint atual](bk-023-p4-d14-final-local-validation-checkpoint.md).

## Registro anterior — estado histórico, supersedido acima

**Atualização — parte 2 do aditivo D-14 concluída, revisão EF02 pendente:**
30/30 observações históricas passaram com limite original de 30 s; diagnóstico
separado openai/300 s: 14,519 s; comparação externa adicional: 17,980 s, ambos
com violação correta. Causalidade do timeout anterior não comprovada. Skips
complementados com os 65 PASS históricos BK-021 e delta produtivo. Nenhuma R5
nova; a global abaixo conserva seus dois failed. Parte 1/128 focais preservados.
[Relatório específico](bk-023-p4-ef02-diagnostic-report.md) ·
[Checkpoint EF02](bk-023-p4-ef02-resumption-checkpoint.md).

Retomada em 03/12/2026 a partir dos controladores e artefatos existentes.
R1–R4 da candidata LF anterior foram reconciliados sem repetição extensa. A única
R5 final concluiu em candidata LF fora do OneDrive: **5.102 passed, 2 failed,
0 errors, 66 skipped, 0 not_run, 60 deselected; exit 1**. É global completa e
vermelha. BK-023 permanece aberto, com revisão independente e CI hospedada pendentes.

## 1. Escopo e autoridade

A D-14 aprovou o plano de remediação e critérios condicionais de encerramento;
não concedeu aceite imediato de P4 nem encerrou BK-023. A implementação T10/T11
existente foi preservada. A rodada altera somente testes, harness, evidências,
documentação e o argumento autorizado do workflow BK-022.

Continuam pendentes a execução hospedada das duas workflows, dependente de
autorização separada de publicação, e a revisão independente final do Claude Code.

## 2. Baseline Git

Worktree `clarus-bk023`, branch `feat/bk-023-systemic-tests`, HEAD
`e6a0d5d0627d576fb1036f5071ec79b73a79cda1`. Auditoria inicial: 12 arquivos
rastreados modificados, 163 entradas não rastreadas e staging vazio. Os onze commits
P1–P3 foram confirmados como ancestrais. O inventário inicial incluiu hashes de todos
os arquivos rastreados e estados dos demais worktrees, obtidos somente por leitura.
Não foram criados commits, push, PR, merge, rebase ou amend.

## 3. Inventário de alterações

O inventário final discrimina o trabalho P4 preexistente e os deltas D-14. Os grupos
principais são: adaptador C01 e seus controles; identidade/seleção/processos R5;
watchdog; runner/evidências; fixture UTC do Panel; ativação CDP do Feedback; testes
de segurança/calendário/identidade; workflow BK-022; documentação e nova rodada de
evidências em `bk-023-evidence/p4-d14/`. Auxiliares em `local-only/` permanecem
ignorados e não integram automaticamente a entrega publicável.

## 4. Ordem B1 → B2 → B3

[Prova de precedência](bk-023-evidence/p4-d14/b1-b2-b3-ordering-proof.json) e
[gate B1 inicial](bk-023-evidence/p4-d14/b1-gate-initial.json): controles negativos
e três validações com PostgreSQL próprio ocorreram com `test_bk023`, antes de
habilitar a identidade F07. O preflight B2 registra o SHA-256 desse gate inicial.
As revalidações posteriores não substituem a prova original da ordem.

B1 executou dump/restore real em sucesso, falha injetada e timeout injetado, com
clone ausente depois de cada caso. O timeout injetado não é apresentado como um
travamento real do PostgreSQL. Separadamente, o teste do watchdog termina uma
árvore própria real e preserva um processo alheio ao executor.

B2 criou cluster PostgreSQL novo, diferente daquele usado em B1, verificou banco,
papel, privilégios e identidade. O focal de oito testes inclui C01 adaptado e
workers F07 reais com rollback/morte. B3 exige R1 verde com o mesmo mapa de fontes,
seleção conhecida, mapeamento C01, inventário de riscos e cleanup preparado antes
do pytest global. A rodada LF repete B1 antes de criar seu banco F07.

## 5. Adaptador C01

`systemic_c01.py` executa o mesmo objeto de código da função histórica, conservando
seu corpo e asserções. Fachadas locais de imports/subprocess não alteram o módulo
histórico nem fazem monkeypatch global. Apenas duas estruturas completas de argv
históricas são traduzidas para operações comprovadamente próprias:

- `docker exec <ID próprio> pg_dump -Fc -U bk023 <banco exato>`;
- `docker exec -i <ID próprio> pg_restore --exit-on-error -U bk023 -d <clone exato>`.

Há ainda duas consultas `--version`. Opções, stdin, timeout e código de saída são
validados. Restore exige o SHA-256 do dump produzido pela mesma fronteira. Não há
substituição arbitrária de strings. O executor efetivo recusa o nome histórico.

Antes dos efeitos, confirma manifesto, ID imutável, labels, imagem, tmpfs, portas
loopback, cluster, autenticação, privilégios, ferramentas e inexistência do clone.
SQL aceita somente consultas de catálogo e CREATE/DROP do nome exato autorizado.
Nome de até 63 bytes, owner e OID impedem descarte de banco preexistente/substituído.
Timeouts SQL são locais às conexões de teste. `finally` e cleanup externo verificam
ausência do clone; nunca operam o contêiner histórico.

Os 14 controles negativos abrangem ID, label, porta, cluster, comando histórico,
opções arbitrárias, host/credenciais, allowlist SQL/banco, restore preexistente,
OID, worker estrangeiro e ownership inconclusivo. A recusa precede efeitos
destrutivos. O nodeid original é explicitamente deselected; o adaptado aparece uma
única vez, com propriedade e resultado no `r5-boundary.json` do executor.

## 6. Identidade F07 exclusiva

Somente R5 aceita `DB_NAME=clarus_f07_bk023` e o banco de teste
`test_clarus_f07_bk023`, em manifesto `r5-f07`, cluster novo e credenciais próprias.
R1–R4 conservam seus nomes/proteções. Bootstrap e fachadas locais dos workers
históricos verificam interpreter, script, arquivo de configuração contido na raiz
própria, host, porta, banco, credenciais, perfil e manifesto. Kill só alcança filhos
vivos retidos pelo launcher. Os arquivos F07 históricos permanecem intactos.

## 7. Auditoria de alvos históricos

Cada execução global publica `historical-target-audit.json`: módulos selecionados,
hashes, chamadas externas, referências fixas e tratamento inspecionado. C01 era o
único caminho selecionado com dump/restore contra contêiner fixo. Outros caminhos
usam subprocessos de configuração/oráculo, cópias temporárias, broker em memória,
fachadas F07 próprias ou controles negativos. Launchers históricos perigosos não
selecionados foram pesquisados quanto à alcançabilidade. Não se descobriu nova
dependência destrutiva compartilhada. Essa inspeção estática complementa, sem
substituir, os guardas de rede/SDK e de identidade dos recursos.

## 8. Caminho executável e execuções R5

O bloqueio incondicional foi substituído por gates verificáveis. A seleção padrão
`not integration` continua vigente, com admissão explícita do único adaptador C01.
Coleta e execução têm contagens separadas; a coleta não soma sucessos ou not_run
ao resultado. A execução global usa um único pytest, orçamento de 10.800 segundos,
watchdog externo e cleanup dos bancos próprios exatos depois de verificar workers.

A primeira tentativa sobre a representação CRLF foi interrompida deliberadamente
após diagnóstico: checkpoint com 3.217 passed, 65 failed, 252 errors, 65 skipped,
1.568 not_run e 60 deselected. Não é execução global completa nem resultado aceito.
O artefato externo de interrupção não é apresentado como JUnit final do pytest.
Das 317 ocorrências vermelhas, 289 rejeitaram corretamente o digest da entrada
Unicode; 27 envolveram subprocessos WSL e uma envolveu deadline de oráculo.
Probes WSL posteriores passaram, sem comprovar a causa inicial. A hipótese de
contenção não é convertida em diagnóstico conclusivo.

O arquivo Unicode do worktree usa CRLF, enquanto Git e o pin produtivo exigem LF.
Uma cópia isolada usa bytes canônicos do Git para arquivos históricos e overlay
somente de testes/workflows. O arquivo produtivo e o pin não foram alterados.
`verify_global_inputs` exige o digest original e Unicode 15.1 antes dos corpos;
não normaliza entradas no runtime. A fixture sintética do controle negativo usa
LF explícito e demonstra que JSON semanticamente idêntico em CRLF é recusado.
O mapa registra essa entrada além dos assets de R4.

A primeira execução LF revelou ausência do plugin Django nos subprocessos pytest
das mutações históricas: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` era herdado sem o `-p`
do executor pai. A comparação focal reproduziu o erro `fixture 'settings' not
found` e passou com plugin explícito. A correção restrita a R5 transmite
`PYTEST_PLUGINS=pytest_django.plugin`, mantendo o autoload fechado. Um teste real
do executor verifica que a fixture funciona no subprocesso. Os resultados
anteriores permanecem separados da rodada posterior a essa correção.
O focal posterior executou as 12 mutações EF02 e o adaptador C01: 13 passed em
571,03 segundos, com JUnit real, sem skips ou erros. Não é uma execução global.

## 9. Smokes corrigidos

Feedback preserva 60 verificações. Panel preserva 59. Widget e S-10/S-11 são
executados novamente. Os resultados por cenário, incluindo tentativas vermelhas,
constam dos JSONs/JUnits da rodada, sem skip/xfail/quarantine.

| Finding original | Tratamento e nova cobertura |
|---|---|
| L-FB-01 | Ativação real do iframe, foco e classificação separada de CSP/Permissions Policy; 60/60, incluindo verificações antes abortadas |
| L-PA-01 | Card canônico v5 consulta o mês elegível que contém a fixture; mantém H/F/T retidos e proporção 2/3 |
| L-PA-02 | Leitor v4 conserva versão e retenção; total de Feedback do mês elegível é 3 |
| L-PA-03 | v5 conserva no-store, famílias retidas, separação de Feedback e total 3 |
| L-PA-04 | Instituição B conserva isolamento; uma avaliação positiva no mês elegível |

Na árvore final após a correção do plugin: Widget PASS (uma linha agregada do
smoke histórico), Feedback 60/60, Panel 59/59, S-10/S-11 2/2: 122 checks agregados,
exit 0 e cleanup dos servidores aprovado. Não são 122 testes pytest.

## 10. Foco e calendário

Feedback usa eventos CDP reais de mouse, com coordenadas derivadas do elemento e
iframe, verificação de hit target, evento trusted e `document.hasFocus()`.
Reativação pelo host precede o foco programático quando necessária; indisponibilidade
restante falha explicitamente. CSP e Permissions Policy recebem classificações e
asserções distintas dentro da verificação original; mensagens não classificadas
também não são descartadas.

A fixture Panel escolhe em UTC o último mês elegível por fechamento + sete dias e
confirma `available_months[0]`, mês v4, coorte v5 e três avaliações pela API real.
Datas sintéticas cobrem dias 1–7, dia 8 às 00:00, viradas de mês/ano e ano bissexto.
A fixture verifica novamente o instante e limita a tentativa de atravessamento da
fronteira; não altera relógio global, produto ou parâmetro de mês da UI.

## 11. CI-H01 e contratos

A única alteração no workflow BK-022 é `--current bk023`. O default do verificador,
closure, pins/digests BK-020/021/022 e contrato corrente permanecem intactos. O modo
histórico retorna a rejeição esperada da árvore evoluída; o corrente passa e seus
controles de mutação continuam exercitados. Validação estrutural YAML, sintaxe,
permissões e verificação de fontes também foram feitas em cópia Linux LF isolada.
Isso não constitui execução completa dos jobs no Ubuntu nem no GitHub Actions.

O workflow novo R1–R3 conserva serviços próprios por job, bind loopback, tmpfs,
imagens com digest e permissões mínimas. **G-D14-14 continua pendente.**

## 12. F-07 e F-10

Pytest usa rootdir do repositório. A conferência exige nodeids com caminho/módulo,
classnames JUnit preenchidos, pares classname/name sem colisão e mesmas contagens
da execução real. R1 permanece sem dependência de serviços.

O mapa inclui 27 assets locais de Widget/Panel — JS produtivo, templates e CSS —
mais a entrada Unicode fixada. Controles alteram assets temporários e verificam
mudança do mapa. Trata-se de identidade estática dos arquivos candidatos, sem
alegação de integridade dos bytes recebidos em runtime pelo navegador. Inventários
históricos não foram repinados.

## 13. R1–R4 e T10

Os resumos finais foram reconciliados com seleção, JUnit, source-sha256 e identidade
dos serviços. `lf-final` conserva R1=85 pytest, R2=209, três R3=47 e R4=122 checks.
`resumption-final` usa R1=86 pytest + 224 JS + verificador, novo B1=3 e B2=8.
As candidatas diferem somente no coletor e seu controle; R2/R3/R4 não foram
reexecutados sobre esses dois hashes. Diferenças em relação a R1=58 resultam dos controles
novos de segurança, calendário, evidências e transmissão do plugin. R2 conserva
209 casos e F08. R3 conserva 43 cenários sistêmicos + quatro integrações históricas.
R1 `lf-final`: 85 pytest + 224 JS + um verificador; R1 da retomada: 86 pytest +
224 JS + um verificador, exit 0. Na retomada, 86 pares JUnit classname/name
únicos e todos os nodeids com módulo; nenhum serviço requerido.

S-14/S-15 continuam verificando Feedback exato sobre Message gerada pelo pipeline,
idempotência, alvos inválidos/cruzados e isolamento. Gates Analytics permanecem
fechados, sem publicação produtiva. A agregação positiva reutiliza o laboratório
F08; a cobertura positiva própria de T10 continua limitada (F-09).

## 14. S-50, S-51 e S-52

As 13 mutações e restaurações originais, recusas S-51 e três rodadas S-52 de 47/47
continuam históricas, preservadas. Controles novos exercitam invariantes atingidas:
C01/F07, selector real, watchdog, calendário, assets, privacidade e plugin filho.
As novas séries S-52 registram ordens efetivas forward/forward/reverse, mapas e
serviços idênticos, ausência de resíduos e zero skips. F-08 permanece: duas
mutações de navegador foram detectadas por deadline, com essa classificação.

## 15. Evidências D-13

Cada perfil publica JSON e JUnit reais, identidade da fonte/ambiente/serviços,
preflight, cleanup, duração monotônica, contagens, skips e deselections. A rodada
D-14 tem índice SHA-256 próprio. As 148 evidências anteriores são preservadas;
versões históricas dos documentos vinculados ao índice anterior são guardadas
para que a atualização do checkpoint não apague o diagnóstico de origem.

Logs brutos e manifests com credenciais permanecem privados. A sanitização retém
status e diagnósticos, removendo caminhos privados, inclusive Windows 8.3 relativos.
Hashes são calculados sobre os artefatos publicáveis finais; nenhum resultado
histórico é usado como se fosse nova execução.

## 16. Falhas e correções durante a remediação

Também permanecem publicados: controle B1 inicialmente vermelho por composição SQL
com Mock; controle de seleção cuja fixture dummy estava no módulo F07; primeira
coleta B2 que recusou o marker no ancestral de módulo; primeira execução R4 cujo
probe da API populou cache de URLs antes das rotas de fixture/shutdown. As correções
foram exclusivamente de harness/controle. O caso R4 teve Widget e Feedback verdes,
Panel abortado antes das 59 verificações e cleanup recusado. Recuperação posterior
comprovou PID, manifesto, banco/media próprios e removeu os resíduos exatos.
O código de saída do Node Panel não capturado não foi inventado.

As cinco falhas legadas originais continuam no relatório histórico: uma de foco
Feedback (com posterior matcher CSP incorreto) e quatro expectativas Panel no mês
inelegível. A remediação conserva a propriedade funcional de cada asserção e
registra resultados novos em rodada distinta.

## 17. Limitações residuais e relógios

Ambiente local Windows/Python/Chrome com Docker Linux e verifier auxiliar em WSL;
isso não prova paridade integral com GitHub Actions nem execução prefork Linux.
Provider é fake determinístico, com restrição de rede mantida. Os skips históricos
de laboratórios especializados não serão tratados como cobertura executada.

F-11: timestamps informam UTC e origem. Foi observada divergência de aproximadamente
15h30 entre Windows e WSL/PostgreSQL. Não houve ajuste de relógios. Durações usam
relógio monotônico; precedência de segurança usa hashes encadeados e etapas do mesmo
controller, sem comparar timestamps de hosts diferentes. UTC−03:00 corresponde a
America/Bahia. [Observação dos relógios](bk-023-evidence/p4-d14/clock-observation.json).

## 18. Segurança e cleanup

Após a saída dos executores, o runner confirmou zero workers, bancos de teste
ausentes e mídia vazia. Foram arquivadas e removidas sete raízes D-14 e seus nove
contêineres próprios, com revalidação por ID/labels/imagem/tmpfs/porta. Os nove
contêineres históricos mantêm IDs e estado parado. Os recursos antigos D-14 já
estavam parados após reinício do daemon: não foram reiniciados nem receberam
probes SQL/Redis; os estados de cleanup de suas execuções são evidências anteriores.
Uma remoção de raiz recusou objeto Git temporário somente leitura; a recuperação
validou CRC, manifesto, owner e ID ausente, e repetiu somente a remoção contida.
Raiz antiga sem manifesto, cópias de fonte e relatórios privados EF04 permanecem
preservados; não houve limpeza por prefixo ou operação sobre recurso histórico.
[Descarte final](bk-023-evidence/p4-d14/resumption-final/cleanup-final.json).

## 19. Git final

O inventário final confirma HEAD `e6a0d5d`, branch esperada, onze ancestrais, staging
vazio, 16 arquivos rastreados modificados (testes/harness e o argumento do workflow)
e arquivos não rastreados P4/D-14. Os 258 arquivos de produção/configuração do
baseline D-14 conservam bytes exatos; não houve alteração de migrations ou pins.
Clarus, clarus-main e clarus-bk022 conservam o status inicial. Os seis worktrees
BK-020 consultados estão limpos e mantêm HEADs do registro inicial; seus status
iniciais estavam indisponíveis pelo Git nativo (exit 128), portanto não se afirma
comparação de conteúdo antes/depois desses seis. Foram somente lidos nesta sessão.
[Auditoria Git](bk-023-evidence/p4-d14/resumption-final/git-final-audit.json).

## 20. Gates pendentes

G-D14-14 depende de autorização separada para publicação e execução hospedada das
duas workflows. G-D14-15 depende da revisão final independente do Claude Code.
Nenhum dos dois é cumprido por validação local do Codex. Os gates locais de B1/B2 e as validações registradas estão comprovados; o gate
de R5 verde não foi cumprido, pois a global completa terminou com dois failed.

## 21. Encaminhamento

A revisão independente deverá conferir a ordem B1/B2/B3, limites de comandos/SQL,
seletores e processos filhos, equivalência do candidato LF, diagnósticos vermelhos,
contagens globais e skips, asserções dos smokes, hashes e cleanup. A coordenação
mantém a decisão posterior de aceite e publicação. BK-023 permanece aberto.


## 22. Retomada local de 03/12/2026

A fase inicial foi somente leitura. Git confirmou branch/HEAD e os onze commits.
Nenhum executor anterior estava ativo em Windows ou WSL. Docker Desktop estava
parado; foi iniciado para inventariar e provisionar recursos próprios. Os nove
contêineres históricos permaneceram parados. Sete contêineres antigos BK-023
estavam parados; suas raízes foram identificadas por manifesto/owner/ID, sem
reiniciá-los. Chrome de uso normal e PostgreSQL Windows sem ownership comprovado
foram preservados. Nenhum cleanup destrutivo foi executado com a global ativa.

A série `lf-final` foi concluída: R1 85 pytest + 224 JS + verificador; R2 209;
R3 47/47 em três rodadas; R4 Widget PASS, Feedback 60/60, Panel 59/59 e S-10/S-11
2/2. JSON e JUnit coincidem. Os mapas com 533 hashes de fontes são iguais, as identidades dos serviços
R3 são as mesmas nas três rodadas, a terceira ordem é a inversão exata das 47 chamadas e os
invariantes de cleanup passaram. A cópia fora do OneDrive preparada antes da
interrupção também contém exatamente esses 533 hashes, mas não tinha R5 final.

A LF anterior (`lf/r5-final-candidate`) terminou com pytest exit 3: 4.789 passed,
1 failed, 23 errors, 66 skipped, 289 not_run e 60 deselected. Não é suíte global
completa: o processo finalizou com INTERNALERROR, embora o campo `complete` do
JSON indique que o hook de encerramento foi chamado. O watchdog não expirou.
Há 12 erros EF02 por plugin Django filho, 11 erros EF04 `scorer_failed`, uma falha
EF06 de contrato corrente e interrupção do coletor durante G07. A causa precisa
dos erros globais EF04 continua sem comprovação. O diagnóstico isolado completou
36 chamadas e retornou `reevaluation equal`; isso não substitui a global.

G07 troca `time.monotonic` no módulo compartilhado por um iterador finito. Depois
da call, o coletor antigo consultava essa função já esgotada e levantava
`StopIteration`. A correção captura a função monotônica no import do coletor;
o controle novo esgota o relógio compartilhado e verifica checkpoint e resultado
final. Não altera produção, duração produtiva de 30 segundos ou teste histórico.
A nova candidata difere da LF anterior somente em `systemic_evidence.py` e seu
teste. Os demais 531 hashes são idênticos. R2/R3/R4 anteriores continuam provas
da candidata anterior, sem alegação de reexecução sobre os dois arquivos novos.

Na nova candidata `resumption-final`: R1 passou com 86 pytest + 224 JS +
verificador. Novo B1 real 3/3 precedeu a criação de outro cluster F07; novo B2
passou 8/8. G07 histórico passou focalmente no recurso somente PostgreSQL.
Duas recusas do launcher foram preservadas: bootstrap de par chamado sobre
manifesto sem Redis e probe F07 sem seleção do adaptador. Não foram falhas dos
corpos de B1/B2 ou tentativas globais. A chamada apropriada foi corrigida apenas
nos controladores locais, sem repetir R1/B1/B2 já aprovados.

B3 passou com 5.230 coletados, 5.170 selecionados, 60 deselected, original C01
explicitamente excluído e adaptador selecionado uma vez. A única R5 concluiu
com 5.102 passed, 2 failed, 0 errors, 66 skipped e 0 not_run, exit 1, em
6.784,199937 segundos (perfil, incluindo coleta/cleanup). O watchdog de 10.800
segundos não expirou e o processo foi recolhido. Fontes permaneceram congeladas
antes/depois. C01 adaptado e G07 passaram dentro da global. A falha EF06 usa
`bk022_capture_contract` contra a árvore evoluída BK-023. A asserção e os pins
históricos permanecem intactos; o verificador corrente aprovado em R1 não
transforma essa falha da global em sucesso.

Os 148 artefatos P4 originais conferem byte a byte com o índice histórico. O
runbook anterior continua disponível no snapshot cujo hash corresponde ao índice.
Há 12 referências ausentes em cópias herdadas incompletas de dois diretórios B1
em `lf/` e `lf-final/`; nenhum arquivo presente divergiu do hash de seu resumo.
Essas cópias não são usadas como prova. Os B1 completos originais e o B1 próprio
de cada candidata permanecem separados e verificáveis. As evidências existentes
foram inventariadas antes de qualquer alteração desta retomada.


## 23. Resultado final, integridade e encaminhamento da retomada

| Prova | Resultado e candidata |
|---|---|
| R1 | `resumption-final`: 86 pytest + 224 JS + verificador, todos verdes |
| R2 | `lf-final`: 209 passed, exit 0 |
| R3 / S-52 | `lf-final`: 47/47 em três rodadas; inversão exata, mesmas fontes/serviços, cleanup aprovado |
| R4 | `lf-final`: Widget PASS; Feedback 60/60; Panel 59/59; S-10/S-11 2/2; 122 checks agregados |
| B1 → B2 | `resumption-final`: 3/3 reais antes de criar outro cluster F07; B2 8/8 |
| R5 | `resumption-final`: global completa, 5.102 passed, 2 failed, 0 errors, 66 skipped, 0 not_run e 60 deselected; exit 1 |

O mapa final contém 533 arquivos. A candidata nova e a LF anterior diferem somente
em `backend/tests/systemic_evidence.py` e `test_systemic_evidence.py`; os outros
531 hashes coincidem. A equivalência com o worktree foi conferida separadamente:
todos os 533 coincidem após comparação de EOL do checkout, com 480 diferenças
brutas de CRLF/LF. Isso foi apenas comparação: nenhum arquivo produtivo ou pin
foi normalizado/alterado. R2/R3/R4 continuam atribuídos à candidata anterior.

Os findings finais são:

- **EF02/plugin:** os 12 mutantes passaram na global. O finding de fixture Django
  ausente foi remediado e confirmado, além do focal anterior 13/13.
- **EF02/timeout novo:** `test_prohibited_module_is_detected[openai]` falhou após
  30,2266716 s: recebeu `timeout` em vez de `operational_boundary_violated`.
  O deadline observado é comprovado; a causa da latência não foi demonstrada.
  Não houve aumento do limite produtivo, relaxamento de asserção ou retry global.
- **EF04:** 113 passed e um skip de symlink no host; 18 mutações passed. Não houve
  `scorer_failed` na global final. A causa exata dos 11 erros de setup da LF anterior
  continua sem prova, mesmo com diagnóstico isolado 36/36 e esta revalidação verde.
- **EF06:** `test_current_capture_inventory_still_matches` continua aplicando
  `bk022_capture_contract` à árvore evoluída; rejeitou `celery_signals.py`. Cinco
  hashes distintos entre os contratos BK-022/BK-023 estão documentados e os bytes
  candidatos coincidem com os pins BK-023. A asserção histórica e ambos os contratos
  permanecem intactos. O verificador corrente verde não converte esse teste em PASS.
- **Coletor G07:** a captura local de `monotonic` corrigiu o INTERNALERROR anterior;
  controle novo, focal histórico e execução global passaram.

Os 66 skips são explícitos: 26 requerem banco `test_clarus_eval_*` descartável,
39 requerem cluster PostgreSQL C.2 provisionado, e um requer permissão de symlink
no host. Não foram criados skips/xfails/quarantine para obter verde. Os 60
deselected pertencem à seleção, incluindo o C01 original mapeado 1:1.

JSON e JUnit brutos têm 5.170 casos/identidades únicos, com mesmas contagens e
zero not_run. A sanitização genérica do runner colidiu parâmetros de caminho em
quatro grupos (24 casos), reduzindo a cópia pública original a 5.150 IDs únicos.
Essa cópia foi preservada, com seus hashes e resultados. Um **suplemento de
privacidade/identidade** acrescenta SHA-256 do nodeid bruto somente aos nomes
colidentes: mantém 5.170 IDs únicos e os mesmos casos, seleção, ordem, outcomes,
contagens e código de saída. O mapa e os hashes dos originais vinculam as cópias.
É transformação de metadados de XML/JSON reais, não nova execução ou JUnit sintético.
R1 mantém seus 86 pares JUnit únicos sem esse problema. A limitação do sanitizador
do runner continua visível e deve ser considerada em execuções futuras.

[JUnit suplementado](bk-023-evidence/p4-d14/resumption-final/r5-final-candidate/identity-preserving/pytest.xml),
[JSON suplementado](bk-023-evidence/p4-d14/resumption-final/r5-final-candidate/identity-preserving/pytest-results.json),
[metadados e hashes da transformação](bk-023-evidence/p4-d14/resumption-final/r5-final-candidate/identity-preserving/metadata.json),
[auditoria de integridade](bk-023-evidence/p4-d14/resumption-final/integrity-audit.json) e
[skips](bk-023-evidence/p4-d14/resumption-final/skips.json).

Os 416 artefatos anteriores inventariados antes desta retomada permanecem byte a
byte, incluindo os 148 P4. Nenhum arquivo presente divergiu dos hashes de seu
resumo. As 12 referências ausentes são exclusivamente cópias B1 herdadas e
incompletas já identificadas; elas não são usadas como prova de candidata nova.
Documentos históricos e seus hashes foram preservados antes de atualizar os
textos correntes. O [índice D-14](bk-023-evidence/p4-d14/sha256.json) vincula os
artefatos finais e os documentos atuais, sem ciclo de hash do próprio índice.

O descarte final removeu nove contêineres e sete raízes D-14, após saída dos
executores e arquivamento privado. Houve recuperação contida de arquivos Git
somente leitura do Windows, registrada separadamente da execução dos testes.
Os nove contêineres históricos continuam presentes e parados. Raiz antiga sem
manifesto, candidatas canônicas e relatórios privados EF04 foram preservados;
a existência de artefatos privados não é apresentada como resíduo de worker/DB.

Claude Code deve revisar limites C01/F07/D-12, precedência B1/B2/B3, o delta de
dois arquivos do coletor, distinção das candidatas, os dois testes vermelhos,
a causalidade EF04 ainda não demonstrada, o suplemento de identidades, os skips
e o cleanup por ID/arquivo. A coordenação decide o tratamento dos findings.
**G-D14-14** segue pendente de autorização de publicação e execução hospedada das
duas workflows. **G-D14-15** segue pendente da revisão independente. A validação
local Linux/LF e a correção CI-H01 não provam execução GitHub Actions.
Não houve commit, push, PR, merge, rebase, amend, reset, clean ou restore destrutivo
no worktree. A remediação está documentada para revisão; **BK-023 não está encerrado**.


## 24. Aditivo D-14 — somente primeira parte

Autoridade desta parte: troca exclusiva do import `current` em
`test_evaluation_phase_ef06_sut.py`, execução focal EF06/BK-022/BK-023, consolidação
dos 66 skips e checkpoint de retomada EF02. O import passa de
`bk022_capture_contract` para `bk023_capture_contract`. A comparação byte a byte
confirma que nenhuma outra linha, asserção, pin ou EOL desse arquivo mudou.
Nenhum código produtivo ou teste EF02 foi modificado.

Foi criada uma nova candidata canônica LF fora do OneDrive:
`clarus-bk023-source-0558e23bfd9442c988a034f05cd80f3a`. Dos 533 hashes de fontes,
532 são iguais à candidata da R5 `resumption-final`; a única diferença é esse
import. A candidata anterior e os resultados R1–R5 permanecem intactos. Não se
atribui a global histórica ao código novo nem se transforma seu exit 1 em zero.

| Focal executado | Passed |
|---|---:|
| EF06 — SUT/fontes, pins, projeção, registros e mutações | 61 |
| EF06 — comparação/consumidores | 31 |
| EF06 — mutações do comparador/independência de imports | 9 |
| Contrato BK-022 | 26 |
| Contrato BK-023 e separação do histórico | 1 |
| **Total** | **128** |

Rodada válida: exit 0, zero failed/errors/skipped/deselected/not_run; 128 pares
JUnit únicos, classnames e nodeids com módulo, mesmas contagens JSON/JUnit.
O teste `test_current_capture_inventory_still_matches` passou com o contrato
BK-023; os contratos/pins históricos permaneceram exercitados e intactos. A
seleção permitiu exatamente esses cinco módulos e recusaria marcadores/fixtures
de DB. Nenhum serviço foi provisionado; o banco ficou bloqueado pelo pytest e
os clientes SDK reais continuaram proibidos pelo conftest existente.

A primeira chamada focal teve 127 passed e um failed: o controlador colocou
`basetemp` dentro da candidata e `test_writer_persisted_reader_and_cli` recusou
corretamente `Unsafe comparison destination`. O rootdir também usava alias
Windows 8.3 e produzia nodeids sem o módulo. A rodada foi preservada em
`aditivo-ef06/focal/`. Corrigiu-se exclusivamente o controlador local para caminho
longo canônico e uma raiz temporária externa própria; a mesma seleção foi
reexecutada uma vez em `focal-final/`, sem mudanças adicionais de código.
A raiz externa foi arquivada, verificada por CRC e removida após saída dos
executores, com owner/containment. Candidata e ambos os conjuntos de resultados
permanecem disponíveis. Recursos históricos e outros worktrees não foram alterados.

[Resumo focal válido](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/summary.json),
[JUnit](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/pytest/pytest.xml),
[JSON](bk-023-evidence/p4-d14/aditivo-ef06/focal-final/pytest/pytest-results.json),
[delta e hashes](bk-023-evidence/p4-d14/aditivo-ef06/code-change.json),
[candidata](bk-023-evidence/p4-d14/aditivo-ef06/candidate-proof.json) e
[cleanup focal](bk-023-evidence/p4-d14/aditivo-ef06/cleanup.json).

A [consolidação dos skips](bk-023-p4-skips-review.md) mantém exatamente 26 + 39 + 1,
com lista nominal original, precondições, requisitos visados, provas parciais e
lacunas. Os 26 exigem laboratório PostgreSQL/pgvector e `test_clarus_eval_*`
(17 fase C + 9 de privilégios); os 39 exigem cluster C.2 identificado, login e
papéis reais; o symlink exige um host que permita criá-lo. As provas simuladas/
sistêmicas relacionadas não substituem essas integrações. A classificação não
concede dispensa; se o aceite exigir tais propriedades, a lacuna deve ser
resolvida por prova válida ou decisão expressa e delimitada de escopo. Nenhum
skip novo foi criado nem esses laboratórios foram executados nesta parte.

**Limite da entrega:** nenhum dos 30 EF02, nenhum diagnóstico de 300 segundos e
nenhuma R5 global foi executado. O timeout EF02 anterior continua pendente, com
limite produtivo de 30 segundos intacto. O finding de import EF06 está corrigido
e validado focalmente, sujeito à confirmação global futura quando autorizada.
O [checkpoint de retomada EF02](bk-023-p4-ef02-resumption-checkpoint.md) identifica
candidata/ambiente, hashes, estado dos recursos, comandos de verificação somente
de leitura e sequência de retomada. A lista/protocolo exatos dos 30 EF02 e do
diagnóstico devem ser recuperados do texto completo do aditivo na ativação da
fase; esta solicitação não os enumerou, e não foi inventada seleção substituta.

O índice D-14 anterior foi preservado byte a byte. Os hashes de documentos nele
contidos correspondem à versão anterior, preservada em `aditivo-ef06/history/`.
O [índice próprio do aditivo](bk-023-evidence/p4-d14/aditivo-ef06/sha256.json) vincula
resultados, documentos atuais e sucessão, sem regravar evidências antigas.
Permanecem pendentes EF02, as deliberações de cobertura, causalidade histórica
EF04, revisão Claude Code e publicação/CI hospedada sob autorização separada.
HEAD `e6a0d5d`, os onze commits e staging vazio permanecem preservados; não houve
commit, push, PR, merge, rebase ou amend. BK-023 permanece aberto.


## 25. Aditivo D-14 — parte 2, diagnóstico controlado EF02

**BK-023 D-14 ADDENDUM PART 2 COMPLETE — EF02 DIAGNOSTIC REVIEW PENDING**

Os quatro parâmetros reais de `test_prohibited_module_is_detected` (openai,
django, psycopg, django.db.models) e os goldens existentes G-01/G-05 passaram
cinco vezes cada, em cinco sessões seriais: **30 PASS, 0 FAIL/ERROR/timeout/skip**.
O limite histórico de 30 s, produto, pins, segurança e asserções foram preservados.
Openai: mediana 14,668 s, máximo 19,450 s em run_scoring. Diagnóstico separado
com timeout=300 reproduziu worker_copy/injeção: 14,519 s e violação correta.
Comparação externa adicional com mesmo Python/base e versões das 59 distribuições:
17,980 s e violação correta, sob maior carga; amostra única, sem inferência causal.

H1 tem correlação com carga sem prova causal; H2 não isolou efeito do OneDrive;
H3 mediu fixtures e identificou limites de estado/cache sem modificar lógica.
Não há telemetria equivalente da R5 falha; não invalidar seu timeout de 30,2266716 s.
As 30 observações, estatísticas, JUnit/JSON reais, PIDs, runtime, tempos de fases
monotônicos, telemetria, diagnósticos e limites constam do
[relatório específico](bk-023-p4-ef02-diagnostic-report.md).

O [complemento dos 66 skips](bk-023-p4-skips-review.md) confirma o log BK-021 de
65 passed em 28/11/2026 e a equivalência de conteúdo de 37 arquivos a b913b03,
sem alegar que esse foi o HEAD registrado da rodada. O delta real de indexing,
processing, embeddings, rag e generation limita a aplicação às integrações
C23/C17/C18/C21/R5 interno C.2 e relacionadas. Guards/catálogo têm suporte
histórico mais direto; symlink não tem execução histórica. Gates seletivos são
decisão da coordenação, sem dispensa nem execução dos 65 nesta etapa.

A mesma candidata LF da parte 1 foi usada; 533 fontes verificadas, worktree
canônico equivalente, 340 evidências anteriores preservadas byte a byte.
Raiz temporária própria arquivada (CRC/SHA verificados) e removida; subprocessos
terminaram; candidata e venvs preservados; nenhum serviço criado ou recurso
histórico alterado. HEAD e onze commits intactos, staging vazio, sem publicação.

Nenhuma nova global: R5 histórica permanece 5.102 passed/2 failed/66 skipped,
zero errors/not_run e 60 deselected. R1–R4/S-52 e EF04 mantêm os estados já
comprovados; não reatribuir resultados entre candidatas. Parte 1 foi aprovada
com limitações conforme coordenação. Revisão Claude Code da parte 2, resolução
EF02, gates de cobertura, eventual confirmação global e GitHub Actions hospedado
continuam pendentes das decisões próprias. BK-023 permanece aberto.

[Checkpoint](bk-023-p4-ef02-resumption-checkpoint.md) ·
[Índice novo](bk-023-evidence/p4-d14/aditivo-ef02-part2/sha256.json).


## 26. Complemento final local D-14 — gate ambiental bloqueado

F1/F2/F5 corrigidos com provas BK-022/overlay e comparação nominal dos seis EF02.
Os 65 especializados passaram em 132,69 s, sem skips/falhas/erros/deselections,
incluindo C17/C23/R5 interno C.2. O symlink histórico passou na única tentativa
Linux/ext4, com venv novo e paths próprios. Candidata final LF preserva 533 fontes;
R1 final passou 86 pytest +224 JS +verificador. R2/R3/S-52/R4 conservam provas
anteriores, com análise dos três deltas de harness/EF06 e produção/UI equivalentes.

O gate de 60 s, com novos PG/Redis identificados ativos, mediu disponível mínimo
0,801 GB (máximo1,318 GB) e CPU média28,42%. Falhou ≥2,5 GB/≤15%; telemetria
CPU/memória/commit/faults/disco/working sets funcionou. Nenhuma global R5 iniciada,
nenhum novo B1/B2/F07/B3 habilitado após a recusa e nenhuma atestação antiga
copiada. Nenhum alerta/duração EF02 global novo foi fabricado. A R5 histórica
permanece vermelha. Recursos novos arquivados/CRC+SHA conferidos/removidos por IDs;
nove históricos preservados; fontes congeladas e Git intacto, sem publicação.

**BK-023 P4 LOCAL VALIDATION PARTIAL — COORDINATION REQUIRED**.
Aguardar nova decisão expressa antes de novo preflight/R5. GitHub Actions hospedado
e revisão independente final permanecem pendentes. Detalhes, métricas, CP-1 a CP-5
e limites no [relatório final local](bk-023-p4-d14-final-local-validation-report.md).
