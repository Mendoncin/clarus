# Cópia de documentos e recuperação

A decisão D-F3C-07 prevê uma cópia diária e retenção inicial de 30 dias,
já declarada no lifecycle do bucket de recuperação. O bucket operacional
continua privado e sem versionamento. O executor autorizado assume o role
de cópia de C0–C4. O role lê apenas o prefixo de documentos na origem e
grava no bucket de recuperação. A identidade da aplicação permanece
bloqueada na recuperação. Instale o timer no executor separado quando a
identidade estiver disponível e autorizada. O serviço exige um profile
explícito e desativa o fallback de credenciais pelo IMDS.

Cada execução cria uma geração nova em `documents/<ambiente>/<geração>/`.
O marcador `started.json` registra a identidade. A listagem captura ETag,
tamanho e data. O GET usa a condição If-Match e o conteúdo precisa
corresponder ao SHA-256 declarado no objeto pelo produto. Cada PUT usa
`If-None-Match: *` e exige o SHA-256 devolvido pelo serviço. A verificação
reúne o conteúdo, a metadata de vínculo e o tipo de conteúdo. O executor
confere a listagem novamente antes de enviar o inventário e grava
`completed.json` por último. O journal privado local registra o inventário
inicial e os objetos com gravação confirmada. Uma geração sem marcador de
conclusão válido fica incompleta. Um ACK perdido torna o estado local
inconclusivo. O verificador independente pode determinar se o marcador
chegou a ser gravado.

Após interrupção, execute novamente. O processo reinicia a cópia em outra
geração, inclusive quando a operação anterior teve ACK ambíguo. As duas
gerações ficam identificáveis e o estado local só avança após confirmação
da nova conclusão. A política de 30 dias expira os objetos, os marcadores
e as gerações incompletas. Uma geração perto da expiração exige nova
verificação de disponibilidade de todos os seus objetos. Proteja os
inventários como dados operacionais privados. Publique para o host apenas
o resumo sanitizado do último backup, conforme o diagnóstico.

### Novas tentativas e retenção do executor

A unidade `clarus-document-backup.service` permite até três novas tentativas
após uma alteração concorrente da origem. Os intervalos são 30, 60 e 120
segundos, dentro do limite de quatro horas da unidade. Cada tentativa relista
a origem e usa uma geração nova com gravações condicionais. O executor mantém
a trava durante os intervalos. Divergência de checksum ou metadata, erro de
autorização, falha de gravação e interrupção terminam a execução. Confira o
resumo da última geração concluída se as tentativas se esgotarem.

Antes da cópia, sob a mesma trava, o executor aplica 30 dias de retenção aos
inventários privados em `/var/lib/clarus-document-backup`. A poda exige
diretório de geração com identidade de ambiente e buckets comprovada. Só
`source.json`, `acknowledged.jsonl` e `inventory.json` regulares, privados e
com mais de 30 dias são elegíveis. A última geração concluída, os recibos de
início e conclusão, e as gerações com inventário final e sem recibo local
coerente ficam preservados. O procedimento de restauração lê sua cópia
independente de inventário e conclusão no bucket de recuperação.

Se um inventário local for necessário para uma restauração, incidente ou
operação pendente, o operador do executor deve criar `retain` dentro do
diretório da geração **antes** de depender desse arquivo. Obtenha a trava
exclusiva no `.lock` do diretório de estado durante a criação e a remoção da
marca. Com essa trava, exporte a evidência para o dossiê privado da operação
quando necessário. Remova `retain` depois de concluído o uso e de confirmada
a preservação da evidência. Somente o executor e seus operadores autorizados
devem ter acesso ao diretório de estado.

## Qualificação de restauração

1. Controle os escritores e identifique ambiente, banco, release, migrations
   e ponto de recuperação. Capture o banco e seu inventário de vínculos no
   mesmo ponto. Associe a geração de documentos por inventário e valide
   cada chave, vínculo, metadata, tamanho e SHA-256. A cadência diária e
   a proximidade de timestamps são insuficientes para definir consistência
   ou garantir um RPO de 24 horas.
2. No laboratório, restaure o dump em um PostgreSQL vazio e descartável.
   Confira seu hash antes de executar `pg_restore`. Restore os documentos
   em uma simulação S3 nova, mantendo o namespace lógico exigido pela
   aplicação. Confira integralmente os bytes antes de aceitar a geração
   e leia de volta os objetos restaurados. Se falhar, descarte apenas o
   alvo de ensaio e reinicie com outro alvo vazio.
3. Confirme a identidade e o ponto recuperado, a versão e as migrations,
   os vínculos persistidos e a compatibilidade do namespace. Percorra
   `verify_document_objects` pelo cursor até `complete=true` e confira a
   contagem integral. A sonda verifica vínculos e metadata. A leitura
   independente anterior verifica os bytes.
4. Execute a prova com `bash tools/ci/c5-restore.sh` em um daemon local
   autorizado e com `requirements-p5-test.lock`. A prova usa PostgreSQL com
   pgvector, duas bases novas, Moto e os comandos Django existentes.

Na Fase 4, uma identidade independente lê e comprova as gerações. O
executor de cópia não relê a recuperação. Snapshots reais de RDS, PITR,
restauração com IAM e adoção de volumes EBS reais exigem qualificação
própria. Qualquer recuperação real exige um ponto autorizado e declaração
da perda potencial de dados depois desse ponto.
