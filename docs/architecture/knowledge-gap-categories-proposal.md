# T05 — taxonomia controlada implementada, publicação pendente

**APPROVED:** lacunas recorrentes por tipos amplos de necessidade, sem perguntas
literais ou categorias livres. **PROPOSED:** taxonomia v1 e parâmetros abaixo.
**PENDING:** corpus aprovado, validação de sensibilidade/qualidade em uso real,
política de publicação e retenção. Consulte a [decisão de divulgação](../analytics-disclosure-decision.md).

## Categorias e regras

| Código estável | Rótulo | Correspondência controlada exemplificativa |
|---|---|---|
| service_channels | Canais de atendimento | canais/horários de atendimento, onde entrar em contato |
| required_documents | Documentação exigida | documentos exigidos/necessários/obrigatórios |
| deadlines | Prazos | prazo, data limite, até quando |
| procedures | Procedimentos | como solicitar/requerer/fazer/proceder, passo a passo |
| requirements | Requisitos | requisitos, critérios de elegibilidade, quem pode participar |
| unknown | Nunca publicado | ausência, ambiguidade, exclusões e classificação insegura |

O código em `apps/conversations/knowledge_gaps.py` é a fonte exata das expressões.
As regras e o corpus local são em português; outros idiomas tendem a unknown.
A normalização faz casefold, NFKD, remoção de acentos e contração de espaços.
Uma única categoria correspondente; zero ou várias → unknown. Números, e-mail,
URLs, negações, citações e texto >500 caracteres são rejeitados conservadoramente.
Não há keywords configuráveis por instituição, classificação LLM, embeddings,
filas ou transferência adicional de perguntas.

A lista de exclusão inclui termos de saúde/diagnóstico, sexualidade/gênero,
religião/política/sindicato/etnia, deficiência, violência/assédio, denúncia,
disciplina/demissão, salários/renda/benefícios, identificação, imigração e questões
criminais. **Uma lista lexical é incompleta**: sinônimos, contexto implícito e
linguagem adversarial podem escapar; categorias amplas também podem implicar
sensibilidade em instituições especializadas. A revisão de operadores deve avaliar
o significado institucional e suspender publicação quando necessário. Não se
aprova publicação de tema sensível pelo fato de seu rótulo ser genérico.

## Captura real e integridade

Chat, Widget e Integration usam `_run_turn`. Quando o resultado RAG é
INSUFFICIENT_CONTEXT, a pergunta daquele turn é classificada na memória, após
criação da resposta e dentro de sua transação curta. Não há lock durante RAG.
A marca usa o mês UTC de `assistant_message.created_at`, Institution/Conversation
do contexto autorizado, categoria e versão. Unicidade por conversa/mês/categoria/
versão impede repetição artificial de mensagem aumentar recorrência.

A captura usa savepoint; falha não interrompe atendimento e tenta registrar
`KnowledgeGapCoverageFailure` para o mês. Falhas simultâneas de armazenamento não
permitem garantir esse marcador: exigem monitoramento operacional e invalidação
de cobertura antes da liberação, que permanece bloqueada em código. Persistir
resposta e marca na mesma transação reduz a lacuna em interrupção do processo.
Não se reconstrói tema histórico por proximidade/ordenação de mensagens.

A migration grava `KnowledgeGapCaptureEpoch` no momento da implantação. Meses
anteriores e o mês parcialmente capturado são `not_classified`. Falhas de cobertura
e retenção também impedem nova consolidação temática desse mês. Unknown não é
convertido em um tema nem exposto em total residual. Registro derivado tem FK para
Conversation, portanto é potencialmente pessoal e não anônimo. Não duplica texto,
resposta, usuário, sessão ou identidade externa; não é registrado no Admin/API.

## Publicação e retenção

Com liberação autorizada apenas em teste isolado, agregam-se conversas distintas
por categoria conhecida/mês/instituição. Piso 10 mais supressão HMAC proposta;
divulga-se somente `recurring`, como aproximação, nunca o total. Ordem alfabética,
sem unknown/outros/residual/somatório. Gate temático independente do de atividade;
ambos bloqueados em produção. Snapshot fica imutável inclusive se outra flag for
liberada depois: mudar a cobertura publicada exige definição nova e revisão.

Limpeza idempotente pelo comando mensal elimina marcas de meses publicados após
até 30 dias, preservando meses ainda não publicados. Essa regra não é TTL absoluto
para períodos retidos pela política. Registros de falha/epoch não contêm perguntas
ou vínculos com indivíduos; sustentam a informação de cobertura. Conversation e
Message não recebem nova retenção retroativa.

## Qualidade efetivamente demonstrada

**VERIFIED no corpus local sintético:** 45 exemplos, 26 predições publicáveis,
25 corretas, precisão 25/26 = 96,15%; cobertura 26/45 = 57,78%; 25/26 intenções
rotuladas detectadas corretamente = 96,15% de recall. Esses denominadores são do
conjunto de teste sintético e não estatísticas de pessoas ou de produção.

O conjunto não foi fornecido nem aprovado pelo proprietário do produto. Conserva
um falso positivo conhecido (`Quais requisitos um diagrama UML representa?`) e um
falso negativo (`O que devo levar para a matrícula?`). Contém ambiguidade,
normalização e temas excluídos, além de testes de concorrência, deduplicação,
falhas, isolamento, cobertura histórica e limpeza. Não demonstra ≥90% em um
**conjunto aprovado**, não mede proteção real contra todos os temas sensíveis e
não justifica liberar publicação. A meta técnica local foi atingida; a condição
de liberação de qualidade permanece **PENDING**.
