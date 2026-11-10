# Administração e operação institucional — BK-018

`/admin/` continua sendo a ferramenta global dos operadores internos Clarus.
`/painel/` é exclusivo de administradores institucionais ativos (`role=admin`)
com Instituição ativa. Membros não administram; administradores institucionais
não são Django staff. Não há troca de instituição nem acesso global pelo painel.
O link **Painel** no Chat é uma conveniência; a autorização é feita no servidor.

## Utilização do painel

Entre pelo login habitual, abra **Painel** e use Visão geral, Documentos,
Assistentes, Usuários, Feedbacks ou Analytics. Os controles funcionam com sessão Django,
CSRF, Templates, ES Modules e CSS próprio, sem build ou serviços de frontend.
Use os botões **Atualizar** para consultar o estado confirmado no servidor.
Não há polling, tentativas automáticas de escrita ou monitoramento da infraestrutura.
Depois de timeout/falha incerta, atualize e confira o resultado antes de repetir.

### Indicadores e privacidade

`GET /api/institution/summary/` deriva todas as consultas de
`request.user.institution_id`, sem cache, parâmetros de instituição ou relatórios
persistidos. Documentos, Assistentes e Integrações usam o estado atual.
Feedback positivo/negativo/total usa `Feedback.created_at` nos últimos 30 dias
móveis. Mudanças posteriores de avaliação afetam o resultado atual desse grupo.

O resumo operacional não disponibiliza estatísticas de conversas individuais
ou de atividade dos usuários. Esse endpoint não consulta Conversas nem Messages e não
retorna contagens, períodos, recortes por Assistente/canal, usuários ativos,
última atividade ou proxies derivados dessas atividades. O campo `conversations`
(incluindo `policy`, `window_start`, `window_end`, `chat`, `widget`, `integration`,
`count` e `disclosure`) foi removido da API. Não há limiar de divulgação substituto.
A contagem mensal anteriormente divulgada permitia subtração da atividade conhecida
de quatro contas para inferir a de uma quinta; ela deixou de estar disponível.
Clientes devem remover a dependência desse campo no resumo. A política vigente
permite a implementação v4 com divulgação sensível bloqueada: volumes exatos de
Conversation/Message/fallback continuam não aprovados. A afirmação anterior de
risco aceito não é aprovação formal.

Indicadores operacionais atuais:

- Assistentes e Integrações: `total`, `active`, `inactive`.
- Documentos: `total`, `pending`, `processing`, `ready`, `failed`,
  `pending_without_file`, `ready_without_chunks`, `potentially_stuck`.
- Feedback: `feedback_30_days` positivo/negativo/total, conforme o contrato
  institucional autorizado existente; não é apresentado como volume de Conversas.
- Atenção operacional limitada e `stuck_after_minutes`.

Nenhum dono, ID de Conversa/Message, pergunta, resposta, snapshot de fonte,
WidgetSession, identidade externa ou metadata é retornado. Cada usuário continua
acessando seu próprio histórico pelo Chat; administradores não recebem override.

### Atenção operacional

A lista contém no máximo dez recursos: Documentos mais antigos primeiro,
seguidos de Assistentes e Integrações quando houver espaço. Os totais continuam
mostrando os estados mesmo quando a lista atingiu seu limite.

| `reason` | Significado e ação |
| --- | --- |
| `processing_failed` | Conferir erro seguro e arquivo; reprocessar deliberadamente se adequado. |
| `pending_without_file` | Enviar arquivo no Documento já criado. |
| `potentially_stuck` | Processing sem atualização há mais de `CLARUS_DOCUMENT_STUCK_MINUTES` (30 por padrão); atualizar antes de decidir reiniciar. |
| `ready_without_chunks` | Documento pronto, mas sem trechos indexados. Atualizar e solicitar apoio se persistir; reprocessamento não garante correção. |
| `assistant_inactive` | Conferir e ativar o Assistente somente se autorizado. |
| `integration_inactive` | Conferir com o responsável pela integração; este painel não altera credenciais. |

Widget não publicado é configuração normal, sem alerta nem contador de falha.
O formulário mostra “Widget não publicado”/“Widget publicado”, atividade do
Assistente, origens permitidas e demais configurações autorizadas. Publicação
continua opt-in e independente de `is_active`.

Os timestamps de atenção são `updated_at` dos recursos operacionais, nunca
atividade individual de Conversa. O alerta de processamento é uma heurística,
não prova de falha, estado exato da fila ou diagnóstico Celery. Não há
observabilidade de Redis, PostgreSQL, OpenAI, infraestrutura ou cobrança.

## Documentos

A lista paginada preserva a paginação padrão (20; máximo 100) e a ordenação por
ID. Filtros `status=pending|processing|ready|failed` e `assistant=<ID positivo de
64 bits>` podem ser combinados dentro da Instituição. Status/IDs inválidos
retornam 400; Assistente de outra instituição não produz resultados.

A criação é explícita em duas etapas: metadados (`POST /api/documents/`) e
arquivo multipart (`POST /api/documents/{id}/file/`). Se o upload falhar, o
Documento fica preservado. Atualize e use **Enviar arquivo** no registro
pendente sem arquivo; não crie uma cópia para contornar o erro. Só PENDING sem
arquivo permite upload. PDF, DOCX e TXT seguem a validação existente (20 MB).
O upload pode publicar processamento assíncrono.

Download usa apenas o endpoint autorizado `/api/documents/{id}/file/`; nunca
URLs de storage. Não há substituição binária atômica: para outro arquivo, crie
outro Documento e avalie a exclusão do anterior.

Estados: PENDING aguarda processamento/arquivo; PROCESSING indica trabalho em
andamento; READY indica extração concluída, **não** comprova indexação; FAILED
indica falha. Erros conhecidos são traduzidos em pt-BR (`corrupted_file`,
`encrypted_file`, `invalid_encoding`, `unsupported_format`, `no_extractable_text`,
`file_missing`, `storage_unavailable`, `internal_error`); códigos desconhecidos
recebem mensagem genérica. Conteúdo extraído, paths e stack traces não são exibidos.

**Processar/reprocessar** usa o POST existente e respeita HTTP 202. Para READY,
a confirmação avisa da remoção temporária dos resultados durante a reconstrução.
Para PROCESSING, avisa que o trabalho pode ainda estar em andamento. Não há
reparo automático nem garantia de que reprocessar resolva indexação.
Excluir exige confirmação e remove fisicamente metadados, arquivo e chunks
associados conforme o ciclo de vida existente; não existe soft delete.

## Assistentes

O painel edita apenas Assistentes já provisionados: `name`, `description`,
`is_active`, `system_prompt`, `widget_enabled`, `widget_allowed_origins`,
`widget_primary_color` e `widget_greeting`. Não oferece criação/exclusão.
O prompt é texto, preserva whitespace e não recebe limite especulativo novo.
Configurações excepcionalmente extensas merecem avaliação de produto separada.

Ativação não publica o Widget. `widget_enabled=true` é uma decisão explícita de
publicação e pode disponibilizar a base configurada e nomes de documentos-fonte
a visitantes anônimos. Revise o conhecimento e as origens permitidas (uma por
linha); a validação de segurança permanece no backend.

**Compatibilidade — mudança intencional e potencialmente incompatível em BK-018:** admins recebem a configuração;
membros recebem apenas ID, public_id, nome, descrição, is_active e timestamps.
`system_prompt` e configurações administrativas de Widget não são expostos a
membros. A seleção no Chat, escritas administrativas e configuração pública
independente do Widget e o protocolo IntegrationSession permanecem compatíveis.
Clientes que antes liam `system_prompt`, `widget_enabled`,
`widget_allowed_origins`, `widget_primary_color` ou `widget_greeting` com
credenciais de membro devem usar uma conta de administrador institucional já
apropriadamente autorizada para configuração ou uma superfície de integração
aprovada para seu caso de uso. Não promova membros para contornar a restrição.
Não existe endpoint alternativo de leitura desses campos para membros.

## Usuários e convites por e-mail

`/api/institution/users/` oferece GET/POST; `/{id}/` oferece GET/PATCH. Sem DELETE.
Criação aceita exatamente `email, first_name, last_name, role`; nomes são opcionais
e o papel padrão documentado é `member`. PATCH aceita exatamente
`first_name, last_name, role, is_active`. E-mail não pode ser reatribuído.
Campos de autoridade, senha, instituição e campos desconhecidos retornam 400.
Leitura: apenas `id, email, first_name, last_name, role, is_active, last_login,
date_joined`. Criação retorna `{user, invitation:{status, detail}}`.

A conta nasce ativa com senha inutilizável, staff/superuser falsos e instituição
derivada do admin. O serviço dedicado emite convite por Django MAILERS; não usa
PasswordResetView, que ignora contas com senha inutilizável. Nenhuma senha é
escolhida ou conhecida pelo administrador. `POST /{id}/invite/` com `{}` reenvia
somente a conta ativa elegível sem senha definida. Não redefine senha existente;
recuperação ordinária de senha está fora deste fluxo.

Configure em ambiente, sem versionar segredos:

```text
CLARUS_PUBLIC_BASE_URL=https://clarus.sua-instituicao.br
DEFAULT_FROM_EMAIL=Clarus <noreply@sua-instituicao.br>
EMAIL_HOST=smtp.sua-instituicao.br
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=1
EMAIL_USE_SSL=0
```

O projeto usa a configuração `MAILERS` do Django 6.1, com SMTP e timeout de 10s.
Nunca usa console como entrega de produção nem imprime o token. Desenvolvimento
pode usar SMTP local configurado; HTTP é permitido no link apenas em DEBUG para
localhost/127.0.0.1. Testes usam locmem e nunca SMTP real. Configure o remetente,
TLS/SSL e permissões de envio com a operação responsável. URL ausente/insegura
causa entrega não confirmada, preservando a conta; não usa Host da requisição.

`handed_off` só é confirmado quando o backend retorna um envio; significa aceite
pelo serviço configurado, **não** entrega garantida à caixa postal. Verifique
spam/rejeições com o serviço de e-mail. Exceção ou retorno zero produz
`delivery_unconfirmed`; a criação continua sendo HTTP 201 com conta preservada.
O painel distingue esses estados e orienta reenvio controlado, sem criar outra
conta. Persistência e e-mail não são atômicos; falha de rede pode ocorrer após
aceite e levar a convites duplicados após reenvio consciente.

Throttles por administrador, com cache existente:
`CLARUS_USER_CREATION_RATE=20/hour` e `CLARUS_INVITATION_RATE=30/hour` (criação
consome também a cota compartilhada de convites). Os limites DRF de cache são
mitigação de abuso, não quotas transacionais exatas sob concorrência.

### Segurança de ativação

Convites usam PasswordResetTokenGenerator com salt específico, UID codificado e
`PASSWORD_RESET_TIMEOUT=86400` segundos (24h), configurável por
`CLARUS_INVITATION_TIMEOUT`. O token depende da senha e do estado institucional
da conta. O link é enviado só ao e-mail registrado; o administrador nunca recebe
URL/token. Senhas são validadas por SetPasswordForm e pelos validadores configurados.

`/acesso/<uid>/<token>/` valida o token e redireciona para URL com
`definir-senha`, guardando apenas um comprovante hash e timestamp na sessão (o token bruto é
substituído antes da persistência pelo middleware). A validação reconstitui
transitoriamente o token com o segredo do gerador, confere o hash e a expiração.
GET não consome o convite. POST tem
CSRF e trava a linha User em transação curta, revalidando token/elegibilidade
antes de salvar a senha. Só um resgate concorrente pode ter sucesso. Após a
mudança de senha, o token fica inválido. Reenvios stateless não garantem que
apenas o último link seja válido: anteriores podem valer até expiração ou ativação.
O gerador Django 6.1.2 inclui senha, last_login, PK, timestamp e e-mail;
o gerador dedicado também inclui Instituição, papel, atividade e o marcador
persistente `session_revocation_id`. Na desativação esse marcador é rotacionado:
convites anteriores, inclusive comprovantes já guardados no navegador, ficam
permanentemente inválidos. Reativação não restaura o marcador anterior. Para
conta ativa sem senha, o administrador pode emitir novo convite pelo reenvio
aprovado. Alterações reversíveis de papel/atividade não são a garantia de revogação.

A página usa CSP estrita do Web, recursos próprios, Cache-Control no-store e
Referrer-Policy no-referrer. Um módulo JavaScript local envia o formulário via
fetch em modo CORS para a mesma origem: isso mantém o Origin real mesmo com
no-referrer (o envio nativo de navegação pode enviar Origin:null). Não relaxa
as verificações Django de origem/CSRF. O formulário requer JavaScript; respostas
de validação são texto, sem HTML dinâmico nem tentativas automáticas de senha.
Não autentica ninguém automaticamente: termina no login habitual. Uma sessão
já autenticada continua sendo da conta original; o fluxo não troca identidades. Conta ou instituição desativada não é reativada por esse fluxo.
Logs HTTP normais do Django redigem a rota de convite; **configure também
redação/exclusão dessa rota no proxy, CDN, APM e access logs de produção**.
Não registre corpos de e-mail, tokens, cookies ou senhas na infraestrutura.
O token é uma credencial bearer; quem obtiver o e-mail/link pode definir a
primeira senha. O sistema não oferece entrega manual ao administrador.

### Papéis, desativação e recuperação

Papéis continuam admin/member. Autorrebaixamento/autodesativação retornam 409
`self_modification_forbidden`, sem atualização parcial. Mudanças de papel/acesso
serializam no lock PostgreSQL da Instituição; depois revalidam ator e alvo.
Remover outro admin exige preservar um admin ativo com senha utilizável;
`last_institution_admin` (409) protege contra contar convidados ainda incapazes
de entrar. Mudar campos comuns do próprio perfil é permitido.

Desativação remove o DRF Token e rotaciona `session_revocation_id` na mesma
transação sob os locks Instituição → User. O hash de autenticação Django inclui
esse marcador, inclusive com `SECRET_KEY_FALLBACKS`; sessões anteriores deixam
de autenticar em `/chat/`, `/painel/` e APIs DRF SessionAuthentication.
Reativação preserva o marcador novo: sessões e Tokens antigos nunca voltam a
funcionar. A senha utilizável continua funcionando para um novo login; contas
sem senha precisam de um novo convite. Vínculo, Conversas e Feedback são preservados.
WidgetSession e IntegrationSession permanecem independentes.

O backend real é `django.contrib.sessions.backends.db`; produção usa cookie de
12h. Apenas apagar linhas de sessão não cobriria um login já autenticado que
salvasse uma nova chave após a desativação. O marcador persistente impede esse
retorno mesmo se a gravação ocorrer depois da reativação. Uma requisição que já
passou pela autenticação antes do commit pode terminar; não há cancelamento de
requisições em andamento. Futuras requisições verificam o hash com o User atual.
O salvamento de contas no Django Admin interno também trava/recarrega User,
revoga credenciais na desativação e preserva marcador e senha read-only contra
formulários antigos. Continua sendo uma ferramenta global dos operadores internos.
A emissão de Token também trava/revalida o User após verificar a senha, rejeitando
estado anterior à revogação. Nenhum lock é mantido durante envio de e-mail/rede.

A migração mínima `accounts.0002_user_session_revocation_id` adiciona uma coluna
UUID nullable, não editável. Contas ativas começam com NULL, mantendo hashes de
sessão e convites existentes; contas já inativas recebem um marcador para não
reviver credenciais legadas. Senhas, ownership e históricos não são alterados.
Aplique a migração antes de iniciar a versão nova em todos os processos; não
mantenha workers antigos validando hashes legados durante o rollout. Um rollback
de código/schema removeria a garantia de revogação e exige encerrar as sessões
institucionais antes de voltar à versão antiga.

Incidentes que impedem autoadministração são recuperados por operadores Clarus no Django Admin;
não há bypass institucional. Caminhos administrativos futuros que reduzam admins
devem adotar o mesmo protocolo de lock/revalidação.

E-mail é globalmente único. Duplicidade, inclusive corrida de criação entre
tenants, retorna mensagem genérica sem revelar a instituição/conta. A diferença
entre criação bem-sucedida e rejeição ainda revela existência limitada de conta;
eliminá-la exigiria outro desenho de identidade.

## Conversas e Feedback

Administradores veem indicadores operacionais e Feedback autorizado. Não recebem conteúdo privado de Conversas
de outros usuários, Widget ou Integrações. Nenhum queryset pessoal foi ampliado e não há
endpoints/links de revisão, exportação, impersonação ou override administrativo.
Ler conteúdo privado exigiria política aprovada separada: canais, aviso aos
usuários, base LGPD/legal, retenção, auditabilidade e papéis autorizados.

Feedback reutiliza **exatamente** o relatório BK-017 `/api/feedback/`, com filtros
rating/assistant e paginação. Mostra data, canal, Assistente, avaliação e comentário.
O campo `message` foi removido do contrato BK-017 pela F06; o relatório não retorna um localizador de Message.
Não há pergunta, resposta, identidade externa ou metadata de sessão. Comentários
ficam intencionalmente visíveis aos admins e podem conter dados pessoais/sensíveis;
use-os apenas para análise autorizada. Não há análise externa, OpenAI ou aprendizado
automático a partir deles.

## Analytics de Produto — BK-019 v4

A seção utiliza Django Templates e JavaScript puro, com seletor de mês UTC completo,
atualização explícita e três grupos: **Utilização**, **Qualidade** e **Conhecimento**.
O relatório de Feedback BK-017 mantém seus filtros e comentários autorizados.
Analytics não inclui comentários, textos privados, identidades ou drilldown.

Utilização apresenta faixas aproximadas de conversas iniciadas e mensagens totais
dos dois papéis, com contribuição limitada por Conversation/mês antes do ruído. Qualidade mantém Feedback positivo/negativo/total e
proporções sobre avaliações recebidas, além do intervalo protegido de fallback.
Conhecimento apresenta categorias controladas recorrentes, sem volumes exatos,
ranking ou soma residual. A interface diferencia dados insuficientes, mês não
consolidado, não classificado, divulgação bloqueada e erro operacional. Supressão
nunca aparece como zero. Estados de carregamento, foco, respostas atrasadas e
renderização por texto são preservados.

Feedback é estado atual atribuído por `Feedback.created_at`; votos posteriores
podem alterar o mês original. Atividade é consolidada, imutável por definição.
Primeira USER considera todo o histórico da conversa. Fallback significa apenas
a resposta formal de contexto insuficiente, não toda resposta insatisfatória.
Temas têm cobertura parcial e não são reconstruídos historicamente.

**APPROVED:** direção funcional com privacidade. **PROPOSED:** parâmetros de faixas,
limiares, orçamento/clipping do ruído geométrico, taxonomia e retenção. **VERIFIED:** somente evidências registradas
no relatório. **PENDING:** riscos de fronteiras, qualidade temática em conjunto
aprovado, retenção definitiva, Feedback exato e IDs sequenciais. Não há autorização
de produção. O [relatório R1/R2](bk-019-r1-r2-remediation.md) limita a garantia ao
mecanismo numérico; não inclui Feedback, IDs nem estados operacionais. Nenhum
perfil vinculante de produção está configurado. Uma reserva mensal durável e o
orçamento cumulativo impedem novas amostragens/reset por troca de versão/política.

Flags backend começam desligadas e têm bloqueios adicionais no código. Um admin
institucional não pode ativá-las. Com a política fechada, aparecem estados
`withheld_by_policy`; Feedback segue disponível, sem erro operacional fictício.
Não existem métricas exatas escondidas em HTML, atributos, JSON de atividade ou
JavaScript. O endpoint usa mês, sem filtros de usuário, sessão ou Assistant.

Operação: migrations normais; `python backend/manage.py analytics_monthly` publica
somente meses elegíveis autorizados e limpa marcas vencidas; `--cleanup-only`
limpa sem publicar. Não há scheduler adicional. Publicação só a partir do oitavo
dia do mês seguinte. Captura começa desligada em configuração independente do
servidor. Marcas expiram no menor prazo entre publicação + 30 dias e fechamento
UTC do mês + 45 dias, mesmo sem publicação. Não há `--force`. `--check-retention`
verifica parâmetros; um agendamento externo ainda precisa ser instalado e
verificado. O [procedimento N2/D8](bk-019-d8-retention-remediation.md) não declara
expurgo automático sem essa configuração.
Não executar configurações isoladas de teste em produção.

Consulte [contrato API](architecture/api.md#bk-019-analytics-v4),
[política e requisitos de liberação](analytics-disclosure-decision.md),
[taxonomia](architecture/knowledge-gap-categories-proposal.md),
[IDs opacos](architecture/public-identifiers-proposal.md) e
[relatório verificável](bk-019-v4-implementation-report.md).

### N2 — classificação não validada e divulgação retida

Temas permanecem retidos até validação independente e aprovação explícita de
produto/privacidade, mesmo que uma flag ordinária esteja ligada. Não há perfil de
domínio habilitado em produção. Administradores institucionais não configuram
categorias, palavras-chave, aprovações ou domínios. Perguntas genéricas, ambíguas
ou com contexto pessoal não suportado retornam unknown. O painel explica que
withheld não significa zero lacunas. Marcas e snapshots temáticos v1 não são
recuperados por essa seção; Feedback e utilização protegida mantêm seus contratos.
Consulte o [relatório da remediação N2](bk-019-n2-remediation-report.md).


## F06 integrated privacy clarification (D04/D06/D08)

Differential privacy applies only to the specified protected H/F/T outputs of the
mechanism, using add/remove adjacency of one complete Conversation and its eligible
derived records. A Conversation is not necessarily one person. Under the applicable
composed mechanism, a person contributing k Conversations has a group-privacy bound
that degrades with k (for pure DP, the likelihood-ratio bound becomes exp(kε), using
the composed Conversation-level ε). This is not a person-level guarantee or a
platform-wide anonymity claim. Sessions, login, IP limits and Widget throttles are
not reliable person-level contribution bounding. F06 adds no fingerprinting,
identity matching, cross-session tracking or per-person cap. F08 assessment is pending.

Feedback (ratings, comments, timestamps, exact counts/pagination and updates) remains
exact and institution-scoped, outside DP. It may change independently of immutable
protected snapshots, without resampling H/F/T or altering ledger/budget. Removing
the BK-017 `message` locator reduces direct correlation; timestamps/comments still
permit participation inference. D04 does not constitute final production acceptance.
`last_login` is retained at existing precision and visible to authorized institution
administrators; private Conversation histories remain owner-only. Secondary
sequential IDs (User/Institution/Assistant/Document/Integration/Feedback) remain in
F06 scope D09; their lower-risk residual inference exposure is not zero.

Chat/Widget and BK-016 v2 use UUIDs; legacy BK-016 remains an open D10 dependency.
See [F06 report](bk-019-f06-implementation-report.md). No publication gate is enabled.
