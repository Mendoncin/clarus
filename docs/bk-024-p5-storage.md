# BK-024 P5 — Fontes documentais privadas

> Registro histórico do P5. Para configuração, implantação, recuperação e limpeza vigentes, consulte [P6-E3](bk-024-p6-e3.md).

O P5 implementa D36 com armazenamento compatível com S3 selecionado por configuração e D37 com Moto local. A revisão independente do Claude Code é o gate de aceite. O contrato de fontes `clarus.capture-source/bk-024/4` é candidato.

## Mapa anterior e pontos de integração

| Área | Comportamento anterior e ponto de integração |
| --- | --- |
| Modelo | `Document.institution` identifica a instituição. `Document.assistant` é validado no escopo institucional. `DocumentFile.document` é uma relação 1:1 com exclusão em cascata. `DocumentFile.file` guarda a chave, e os demais campos conservam nome original, tipo canônico, tamanho e data. [Modelos](../backend/apps/documents/models.py) |
| Django e arquivos estáticos | O backend padrão era `FileSystemStorage`, com chaves `documents/<UUID>.<ext>` e `MEDIA_ROOT` configurável. As rotas não publicavam o diretório de mídia. `MEDIA_URL` não era usado para documentos. O alias de arquivos estáticos é independente. [Settings base](../backend/config/settings/base.py) · [Rotas](../backend/config/urls.py) |
| API e validação | O nome do cliente é normalizado a basename, com limite de 255 caracteres. PDF e DOCX exigem assinatura mínima, TXT exige UTF-8 sem NUL, o MIME deve corresponder à extensão, e o limite é 20 MiB. A autorização filtra o documento por instituição e exige administração para escrita. O GET serve um anexo pelo Django e o Admin mostra metadados. [Validação](../backend/apps/documents/file_validation.py) · [Views](../backend/apps/documents/views.py) |
| Worker e RAG | Celery recebe IDs e geração após o commit. O claim confirma documento e arquivo associados, e a escrita usa geração e tentativa. A leitura já usava `FileField.open()`, mas acumulava os bytes em memória. Os extratores PDF e DOCX precisam de seek. TXT usa decodificação incremental, e a indexação consome o texto persistido. [Processamento](../backend/apps/documents/processing.py) · [Indexação](../backend/apps/documents/indexing.py) |
| Exclusão e recuperação | A exclusão local usa `post_delete` e `on_commit`. Antes do P5, um crash entre gravação e vínculo ou durante a limpeza podia deixar o blob sem rastreamento. `/process/` refaz extração e índice em nova geração. O P4 sondava existência do arquivo no backend antes de agendar trabalho perdido, com revalidação sob lock. [Signals](../backend/apps/documents/signals.py) · [Reconciliação](../backend/apps/documents/recovery.py) |
| Filesystem | O caminho normal de upload, download e tarefas não chamava `.path`, `os.path.exists()`, `rename()` nem `os.remove()` diretamente. A avaliação offline tem verificações deliberadas de `MEDIA_ROOT` e caminhos de relatórios. Os testes locais continuam verificando o diretório temporário de mídia. [Avaliação offline](../backend/apps/documents/evaluation/corpus.py) · [Testes locais](../backend/tests/test_document_files.py) |
| Implantação | O Dockerfile instala o lock com hashes e entrega o mesmo código a API e worker. O Compose histórico monta mídia para o perfil local, e P4 sobrepõe o transporte Valkey TLS. A prova S3 usa processos próprios e diretórios temporários distintos. [Dockerfile](../Dockerfile) · [Compose](../compose.yaml) · [Compose P4](../compose.bk024-p4.yaml) |

## Configuração

A opção padrão é `CLARUS_DOCUMENT_STORAGE=filesystem`. Com `s3`, o Django registra o alias `document_objects` e o ciclo de `DocumentFile` usa operações de domínio do backend `PrivateDocumentStorage`. A escolha de Boto3 direto permite PUT condicional, checksum, validação de escopo e exclusão condicional sem uma segunda camada de armazenamento. O campo continua guardando uma chave e a API não serializa o campo físico. Objetos com chave S3 usam o alias configurado e vínculos locais usam o armazenamento Django local. Para servir documentos preexistentes em implantação S3, preserve o `MEDIA_ROOT` e sua montagem onde forem necessários. [Configuração](../backend/config/settings/document_storage.py) · [Backend](../backend/apps/documents/s3_storage.py)

| Variável | Uso |
| --- | --- |
| `CLARUS_S3_BUCKET` | Obrigatória, com nome de bucket sem pontos. Use um bucket dedicado, privado e sem versionamento para a política de exclusão do P5. |
| `CLARUS_S3_REGION` | Região de assinatura obrigatória e acordada com o provider. |
| `CLARUS_S3_ENDPOINT` | Origem explícita. Produção exige HTTPS e rejeita loopback, IPs privados literais, hosts locais ou identificados como Moto. HTTP é admitido apenas para IP loopback fora de produção. As requisições S3 da SDK são confinadas à origem configurada e, em modo virtual, ao hostname desse bucket. |
| `CLARUS_S3_CREDENTIALS` | Escolha `static` para par explícito ou `identity` para a cadeia de credenciais da SDK em HTTPS. Para `static`, forneça `CLARUS_S3_ACCESS_KEY_ID`, `CLARUS_S3_SECRET_ACCESS_KEY` e `CLARUS_S3_SESSION_TOKEN` quando as credenciais exigirem token. Para `identity`, configure a origem de identidade no ambiente e verifique a resolução com as permissões da função de implantação. |
| `CLARUS_S3_CA_FILE` | Bundle de CA opcional. A configuração valida o bundle e a SDK verifica cadeia e hostname. Os nomes `CLARUS_S3_VERIFY_TLS`, `CLARUS_S3_ACL` e `CLARUS_S3_PUBLIC_URL` são rejeitados. |
| `CLARUS_S3_ADDRESSING_STYLE` | `path` por padrão. `virtual` requer DNS e HTTPS, com certificado válido para o hostname que inclui o bucket. |
| `CLARUS_S3_CONNECT_TIMEOUT` e `CLARUS_S3_READ_TIMEOUT` | 3 s e 10 s. Limites de configuração 1–10 s e 1–30 s. São timeouts de conexão e leitura de socket. |
| `CLARUS_S3_PUT_ATTEMPTS` | 2 por padrão, entre 1 e 3. Cada tentativa SDK usa uma chamada normal e o Clarus só repete um PUT ambíguo após sondar a chave e obter ausência. |
| `MEDIA_ROOT` | Diretório privado usado pelo backend local. Produção com filesystem exige valor explícito. |

Boto3 `1.42.61` está no conjunto de runtime, com Botocore `1.42.97` e s3transfer `0.16.1` no lock. O único ajuste de versão de dependência histórica do lock é python-dateutil `4.0.0` → `2.9.0.post0`, exigido pelo intervalo do Botocore. Moto `5.1.22` é exclusivo do ambiente de teste. Use um ambiente próprio para MotoServer porque o extra `server` limita a versão de Pydantic. [Lock](../requirements.lock) · [Dependências do emulador](../requirements-p5-test.txt)

## Privacidade e menor privilégio

A chave `d/s3/<namespace>/<instituição>/<documento>/<uuid>` usa somente IDs internos, namespace de 20 hexadecimais derivado de origem e bucket e UUID aleatório de 32 hexadecimais. O token de propriedade é outro UUID e o SHA-256 corresponde ao conteúdo aceito. O PostgreSQL impõe unicidade às chaves com token S3. O backend valida namespace, instituição e documento antes da operação remota. Downloads e writes continuam autorizados a partir do vínculo PostgreSQL, e workers confirmam vínculo e geração antes de usar a chave. Nenhum fluxo de API fornece URL de objeto, URL assinada ou token de propriedade.

O PUT omite ACL e grants e usa `If-None-Match: *`. A aplicação usa chaves imutáveis dentro do prefixo `d/s3/*`. Configure bloqueio de acesso público e política sem grants anônimos no provider. Isole os escritores do prefixo e impeça mudanças externas de ACL, sobrescritas ou exclusão fora do procedimento de operação. O P5 suporta exclusão física em bucket sem versionamento. Política de bucket, retenção e bloqueio de objetos são controles do operador. [PUT condicional](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/put_object.html)

| Processo | Capacidade sobre objetos |
| --- | --- |
| API | `PutObject` e `GetObject`, que cobre a leitura de metadados pelo HEAD. |
| Worker e reconciliador | `GetObject` para leitura do worker e sondagem HEAD do reconciliador. |
| Limpeza | `GetObject` para validar o token no HEAD e `DeleteObject` para exclusão condicional pelo ETag observado. O ETag serve à precondição de exclusão. A integridade de conteúdo usa SHA-256. |

A aplicação não enumera, cria ou exclui buckets. Onde o provider responde 403 por objeto ausente sem privilégio de listagem, a aplicação trata o resultado como indisponibilidade e conserva a pendência. Se o provider exigir `ListBucket` para distinguir ausência por HEAD, avalie esse grant adicional restrito ao bucket dedicado e verifique a semântica do endpoint. A operação de limpeza nunca usa um 403 como prova de ausência. [HEAD, permissão e diferença entre 403 e 404](https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/head_object.html)

## Upload, integridade e consistência

O handler limita os bytes durante a leitura multipart. O parser exige delimitador final quando recebeu um arquivo e compara o tamanho do envelope quando informado. O serializer preserva as validações do BK-021. PDF e DOCX com assinatura compatível seguem as validações estruturais do worker. A gravação S3 usa uma leitura incremental com blocos de 64 KiB para conferir quantidade real e SHA-256 e usa PUT único com stream seekable, tamanho e checksum. Ao confirmar um PUT ambíguo, verifica propriedade, tamanho e digest. Se o HEAD não confirmar o checksum esperado, lê e verifica o conteúdo. A leitura segue o limite de 20 MiB, compara hash e tamanho do binário e fecha o corpo de rede. O arquivo temporário privado oferece seek para os extratores e também permite que o Django devolva erros antes de iniciar o download. O temporário é fechado em sucesso e falha. O arquivo local mantém seu fluxo de download, com leitura limitada para o worker.

| Janela | Tratamento |
| --- | --- |
| A · Antes do PUT | A tentativa reserva chave e token no PostgreSQL em transação própria. O documento segue PENDING sem vínculo. Uma reserva sem objeto é sondada após o prazo de carência. |
| B/C · PUT persistido, vínculo PostgreSQL falha | A transação grava o vínculo, consome a reserva e registra a publicação pós-commit. Se falhar, a reserva persistida mantém a propriedade necessária à limpeza. Nenhum vínculo definitivo é criado antes da confirmação do objeto. Em resultado incerto do commit, o cleaner consulta o estado persistido. |
| D · Crash entre PUT e vínculo | Após reiniciar, a reserva permanece visível. A limpeza bloqueia a linha da reserva e confirma escopo, token e ausência de vínculo antes de excluir. |
| E · Timeout/reenvio | O retry de PUT usa a mesma chave, a mesma precondição e a mesma propriedade. O HEAD pode confirmar um PUT cujo aceite se perdeu. Novo POST usa nova chave, mas o lock do documento e a relação 1:1 permitem só um vínculo. Uma operação concorrente perdedora deixa apenas a própria reserva. |
| F/G · Exclusão e falha de exclusão | A remoção do vínculo e o registro da limpeza confirmam na mesma transação. O comando usa `SKIP LOCKED` e mantém falhas com nova data após 5 min. Para reservas de upload, espera 1 h desde a criação e exige nova observação após 1 h a partir da primeira ausência ou da última exclusão confirmada. |
| H · Worker concorrente | O worker conserva o fencing de geração e tentativa. Uma entrega obsoleta é descartada no claim. A leitura de uma execução já reclamada usa objeto imutável; uma nova geração invalida a escrita de resultado anterior. |
| I · Reconciliação P4 | O reconciliador sonda o objeto antes de iniciar recuperação e antes de republicar intento S3 já confirmado no banco. Ausência, indisponibilidade e divergência de integridade têm contadores separados. Um objeto indisponível é reavaliado após a janela de alerta, sem republicação contínua. Se o objeto desaparecer depois da última sonda, o worker distingue ausência de falha transitória. R2/R3 continuam usando seus estados persistidos de indexação. |

A reserva fixa a chave e bloqueia o concorrente durante a operação. A API só bloqueia o documento na etapa final do vínculo, após o I/O. O cleaner filtra pelo namespace e usa `HEAD` para validar propriedade, consulta de vínculo e `DELETE If-Match`. Um provider que ignora precondições ou aceita uma gravação atrasada além da janela de observação requer auditoria e tratamento operacional. Se houver mudança de namespace, mantenha os processos de limpeza com a configuração original até drenar as pendências. A aplicação nunca usa uma listagem do bucket para decidir uma exclusão em massa.

## Operação, migrations e segurança

A migration `documents.0009_private_document_objects` acrescenta SHA-256 e token ao vínculo, um índice único parcial e uma tabela de reservas e exclusões com índice por namespace e prazo. O valor padrão do SHA-256 em banco e o token nulo permitem ler vínculos antigos. A tabela de limpeza usa chave primária textual e não precisa de grant de sequência. Execute migrations como `clarus_owner`, depois aplique e verifique `deploy/postgres/grants.sql`. O papel `clarus_app` tem SELECT, INSERT, UPDATE e DELETE apenas conforme a política existente e a nova linha da tabela de limpeza. A permissão de `documents_documentfile` permanece SELECT, INSERT e DELETE. [Migration](../backend/apps/documents/migrations/0009_private_document_objects.py) · [Grants](../deploy/postgres/grants.sql)

Valide primeiro o schema e os grants e coordene a mudança de API, worker, reconciliador e limpador antes de habilitar S3. Código antigo trata chaves S3 como caminhos locais. O rollback da migration foi exercitado em base vazia de objetos S3. Com vínculos ou reservas já criados, preserve e drene esse estado antes de considerar retirada das colunas ou da tabela. Para pausar gravações remotas, coordene a suspensão do ingresso e preserve a configuração S3 nos processos que ainda leem ou drenam objetos. A transferência de arquivos entre backends requer procedimento separado com planejamento e autorização.

Execute periodicamente como identidade autorizada, com a configuração do namespace correspondente:

```bash
python backend/manage.py cleanup_document_objects --limit 25 --max-seconds 45
python backend/manage.py reconcile_jobs --dry-run
```

O orçamento da limpeza limita o início de novas operações. A última requisição já iniciada segue os timeouts de rede. Monitore erros de propriedade ou integridade, registros pendentes por namespace, a idade de `due_at` e ciclos `retry` como sinais de intervenção. Os eventos `storage.operation` e `storage.failure` usam o envelope BK-022 com ação, latência e IDs institucionais e de documento. O registro omite o conteúdo, o nome original, a chave, a URL e a credencial. Os eventos de processamento e publicação conservam seus contratos.

## Prova local com Moto

Em um ambiente novo de runtime, instale o lock com hashes e os pins de pytest e Ruff. Use `moto[s3]==5.1.22` nesse ambiente para os testes isolados e instale `requirements-p5-test.txt` em outro ambiente para o executável `moto_server`. A fixture de testes interceptados aponta para uma origem loopback explícita, fixa as credenciais, desativa a descoberta automática de credenciais e impede o SDK de abrir conexões. A prova sistêmica usa MotoServer loopback e um ambiente restrito aos parâmetros sintéticos, sem ler o `.env`.

```bash
PYTHON_DOTENV_DISABLED=1 pytest -q backend/tests/test_bk024_p5_storage.py
```

Para a prova entre processos, use contêineres descartáveis com PostgreSQL/pgvector e Valkey, volumes tmpfs e portas publicadas somente em loopback. Use as imagens pinadas do Compose local e P4. Monte `deploy/postgres` e `deploy/postgres/initdb` somente leitura no PostgreSQL e inicialize `clarus_local` com `clarus_admin`. Para o fixture, o password de `clarus_app` deve coincidir com o marcador sintético em `verify.py`. Configure para Valkey o password sintético indicado no mesmo script. Confira nome, labels e portas dos recursos locais, execute migration e grants como owner e inicie o ensaio.

```bash
python deploy/bk024-p5/verify.py \
  --pg-port "$PG_TEST_PORT" --valkey-port "$VALKEY_TEST_PORT" \
  --moto-server "$MOTO_VENV/bin/moto_server"
```

O ensaio inicia Gunicorn, Celery prefork e MotoServer, com diretórios privados distintos para web e worker. Executa upload, download, TXT/PDF/DOCX, busca RAG e isolamento em duas instituições. Interrompe o worker, simula a perda de uma publicação antes do claim e valida recuperação pelo P4 e reprocessamento. Outro processo morre após o PUT e antes do vínculo para provar limpeza após o crash. O encerramento do ensaio encerra seus processos e remove seus diretórios temporários. Desligue os dois contêineres identificados como descartáveis. Nenhum provider externo é necessário. [Prova](../deploy/bk024-p5/verify.py)

Moto exercita o protocolo compatível e as operações locais. As falhas de autorização, assinatura e região que o Moto não reproduz fielmente são injetadas na fronteira da SDK. Antes da implantação, valide IAM, ausência com e sem listagem, comportamento condicional, versão do bucket, TLS e cadeias de confiança no provider escolhido. Valkey plaintext pertence à prova em loopback. O smoke da configuração TLS do P4 usa a configuração sintética separada do P4.

## Contratos e pendências

`python -m tests.verify_bk022_sources --historical-only` verifica os históricos. Para `/4`, use `--current bk024` com `PYTHONPATH=backend`. `/3` conserva a árvore em `6705839aea676d281b3634cb8adc44895e499fea` e SHA-256 `f1c9ab0da081468963bdaee466a429cf36d9f2239da6298899528c985950314d`. `/4` inclui os novos módulos, command, migration, configuração e locks. A descoberta P3-N04 conserva os testes de aliases e bindings dinâmicos, incluindo uma mutação no alias de storage com o hash do chamador atualizado. [Manifesto candidato](../backend/tests/fixtures/bk024_capture_v4.json)

| Gate | Interação com P5 |
| --- | --- |
| P4RR-N01 e P4R-N01 | A retenção de slot em situações específicas e o orçamento vitalício continuam. Um intento de publicação S3 cujo objeto passa a falhar fica adiado para nova sonda e pode continuar a ocupar o slot institucional. |
| P4RR-N02 | Migração e rollout coordenado são necessários antes de habilitar o backend. |
| P4RR-N03/N04 e P4R-N03–N06 | Mantêm-se os findings anteriores de recuperação administrativa e visibilidade operacional. Os contadores de storage e o comando de limpeza acrescentam evidência para este pacote e não encerram esses findings. [Reconciliação P4](bk-024-p4-reconciliacao.md) |
| SH-09 | A admissão concorrente continua aproximada. A habilitação de limites financeiros contratuais depende dos gates BK-021/P4. |
| P2-F01, ingress e TLS | O gate de segurança de pgvector e a validação de ingress/TLS reais permanecem requisitos de produção. [Política HTTP](bk-024-p3-http-contracts.md) |
| Operação do storage | Confirme política do bucket, compatibilidade S3, spool privado dimensionado à concorrência, limites de ingress/corpo/timeout e alertas para acúmulo de reservas. O orçamento de memória e disco precisa de aferição com carga representativa. |

A revisão independente deve repetir o caso de commit incerto, a proteção contra corrida da limpeza, a rejeição de chaves forjadas e a validação de objetos privados, além de conferir a closure candidata e os gates de implantação.

## Inventário e validação do candidato

O inventário `/4` contém 60 raízes, 219 arquivos e 71 referências dinâmicas. O SHA-256 é `d690da024c8ec91bf37f0a566014379db3734c141ead4b67a45c79b189d8e2a5`. O caminho do baseline `/3` foi fixado no verificador histórico e o seletor corrente aponta para `/4`. Os manifestos `/1`, `/2` e `/3` conservam seus digests.

A prova P5 verificou seis documentos, um TXT, PDF e DOCX em cada instituição, com downloads autorizados e buscas RAG escopadas. O worker foi substituído após `SIGKILL` e terminou uma publicação recuperada após perda antes do claim. A primeira execução após a falha ganhou a tentativa 1 e a geração permaneceu 0. O reprocessamento administrativo confirmou geração 1 e tentativa 2. Um processo interrompido após PUT deixou uma reserva sem vínculo. A limpeza removeu o objeto, confirmou ausência em outro ciclo e não removeu o arquivo temporário preexistente da prova. Um endpoint indisponível gerou 503 e um MotoServer TLS com certificado não confiável foi rejeitado pela SDK.

A prova de schema aplicou `0009` como owner, voltou a `0008` com a tabela sem objetos S3 e reaplicou `0009`. Os grants foram verificados pelo modo `verify_only` e o fluxo sistêmico executou como `clarus_app`. Na regressão P4, o predicado existente de elegibilidade passou a integrar a consulta que bloqueia o candidato. Isso evita que um concorrente bloqueie uma linha cujo intento já foi registrado e ainda aguarda publicação. A política de slots e o orçamento de recuperação conservam os limites registrados no P4.

| Validação executada no P5 | Resultado |
| --- | --- |
| Suite especializada | 570 passaram, incluindo filesystem, API, Admin, segurança documental, RAG, observabilidade, reconciliação P4, D29/D38 e Moto. |
| Seleção P5 | 43 testes passaram isoladamente. Credencial, região e permissão foram verificadas com configuração e respostas injetadas na SDK. |
| Prova entre processos | Gunicorn, Celery prefork, PostgreSQL, Valkey, MotoServer e IA sintética. Seis documentos em duas instituições chegaram a READY com índice concluído. A perda da publicação, o crash após PUT, a limpeza e o desligamento do MotoServer foram exercitados. |
| D29/D38 e P4 | 51 testes passaram na seleção específica. |
| R1 | 164 testes Python, uma verificação de fontes e 224 testes JavaScript passaram. |
| R2 | 209 testes passaram. |
| R3 | 43 testes sistêmicos e quatro integrações históricas passaram. |
| PostgreSQL e smoke | Harness P1 com oito testes de papéis, fixture P2 com PostgreSQL 18.7 e pgvector 0.8.6, e smoke completo com Valkey TLS/ACL do P4 passaram. Os perfis R2/R3 usaram a imagem histórica PostgreSQL 18.6 e pgvector 0.8.7. |
| Controles estáticos | Ruff, formatação, `git diff --check`, dependências e contratos de fontes passaram. |

As seleções têm sobreposição. O índice SHA-256 das evidências da execução está fora do repositório. P0 a P4 conservam o status de revisão registrado para cada etapa.
