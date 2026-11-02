# T05 nível 2 — proposta futura de categorias de lacunas

**Status: proposta, não implementada. T05: PARTIAL / PENDING PRODUCT EVOLUTION.**
A política vigente é a [divulgação restrita de BK-019](../analytics-disclosure-decision.md).
Esta nota não autoriza processamento ou publicação de categorias.

## Objetivo e níveis

- Nível 1 técnico existente: reconhecer a resposta determinística insufficient_context.
  Fallback e insufficient_context descrevem o mesmo evento; não são duas medições
  independentes. Seu volume não é divulgado no Analytics restrito atual.
- Nível 2 futuro: identificar categorias institucionais recorrentes de lacunas,
  sem revelar as perguntas individuais. Exemplos ilustrativos como Alvarás ou
  Documentação necessária não constituem uma taxonomia universal aprovada.
- Nível 3 não autorizado: consultar perguntas privadas, buscar livremente assuntos
  nas transcrições ou exportar Conversas e identidades.

## Fontes e momento de classificação

Considerar a classificação no serviço de turno, quando o RAG retorna
insufficient_context e a pergunta original e o resultado ainda estão disponíveis
em memória. Isso evita reconstruir pares USER/ASSISTANT por ordem histórica, que
não é confiável sob concorrência e falhas técnicas.

Uma eventual classificação deve corresponder à resposta determinística realmente
persistida. Falha técnica sem ASSISTANT Message não cria evento de lacuna. A
persistência futura pode compartilhar a transação curta da resposta; nenhum lock
de banco deve abranger chamada a provedor. Falha de categorização deve resultar em
unknown/unclassified, sem bloquear ou alterar o resultado RAG existente.

## Abordagem mínima a avaliar

Preferir taxonomia controlada, aprovada por Instituição e eventualmente Assistente,
com códigos estáveis e versionados. Avaliar regras locais determinísticas sobre a
pergunta transitória, sem outra chamada LLM, contra um conjunto de avaliação
aprovado. Não derivar rótulos livres do texto e não reutilizar universalmente a
mesma taxonomia. Ambiguidade/ausência de evidência produz categoria desconhecida,
não um tema inventado. Categorias desconhecidas não devem ecoar texto da pergunta.

Classificação por provedor não está aprovada: criaria novo processamento de texto
privado, custo, latência e dependência. Uma decisão futura teria de especificar
transferência de dados, finalidade, limites financeiros e de tempo, comportamento
em falhas e avaliação de qualidade. Embeddings e filas também não são presumidos
necessários nem autorizados por esta proposta.

## Dados mínimos e impacto de schema esperado

A solução futura provavelmente exigiria migração para taxonomia/versionamento e
um registro mínimo de categoria: Institution, Assistant, código aprovado, versão
da taxonomia/classificador e referência temporal com granularidade aprovada.

Idempotência e exclusão precisam de decisão: uma referência interna única ao
ASSISTANT Message, ou outra chave de evento aprovada, pode evitar duplicação. Uma
FK deve ficar estritamente interna, com política explícita de exclusão/retenção;
nunca virar drilldown administrativo. Não duplicar pergunta, resposta, comentário,
source snapshot, User, sessão ou identidade externa no registro de categoria.
Nenhum modelo, migração, tarefa, fila ou endpoint é criado nesta remediação.

## Controles de privacidade e operação

- Ownership derivado do turno confiável; nenhuma Instituição vem de input cliente.
- Somente códigos/rótulos aprovados, sem texto pessoal; revisar taxonomias e mudanças
  para impedir rótulos contendo PII ou categorias feitas para identificar alguém.
- Categorias pequenas podem facilitar inferência mesmo sem texto. Thresholds ou
  buckets não garantem anonimato; publicação exige decisão separada e adversarial.
- Definir prazo de retenção, descarte, efeito da exclusão da Conversa e acesso aos
  dados internos antes de persistir. Não definir um prazo arbitrário nesta proposta.
- Auditar alterações de taxonomia, classificador e política sem logar perguntas.
- Informar aos administradores erro de classificação, cobertura e seleção da amostra;
  ausência de categoria não prova ausência de lacuna. Comparações entre versões
  precisam declarar mudanças de significado.

## Testes propostos e decisões pendentes

Testar três canais, concorrência/idempotência, somente fallback real, respostas
normais/incerteza/falhas, unknown, mudanças de versão, exclusão/retenção, isolamento
institucional, rótulos com PII e ausência de texto/identidade em respostas e logs.
Avaliar precisão e cobertura por taxonomia em dados de teste aprovados; testar
reidentificação por categorias pequenas e filtros combinados.

Antes de implementar: aprovar finalidade, taxonomia e mantenedores, base de
processamento/avisos, retenção, schema/referência interna, orçamento, algoritmo,
limites de qualidade, permissão de divulgação e granularidade. Não criar endpoint
de perguntas, busca temática irrestrita ou exportação. O Analytics atual continua
restrito a Feedback até nova decisão explícita.
