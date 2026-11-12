// D-N1(a): canonical v5 presentation. Unavailable protected values stay unavailable.
export function renderCohortReport(doc, data) {
  const root = doc.getElementById('analytics-metrics');
  root.replaceChildren();
  const states = {not_published:'Publicação pendente',not_consolidated:'Período não consolidado',withheld_by_policy:'Divulgação bloqueada pela política',insufficient_protected_evidence:'Evidência protegida insuficiente',classification_unavailable:'Classificação indisponível'};
  const state = x => states[x?.state] || 'Indicador indisponível';
  const element = (tag, text) => {const node=doc.createElement(tag);node.textContent=String(text);return node;};
  const group = (title, entries) => {const card=element('article','');card.append(element('h2',title));const list=element('dl','');for(const [name,value] of entries)list.append(element('dt',name),element('dd',value));card.append(list);root.append(card);};
  const bp = x => Number.isInteger(x) && x>=0 && x<=10000;
  const volume = data.utilization?.conversations_started;
  let volumeText = volume?.state==='interval' && Number.isSafeInteger(volume.lower) && Number.isSafeInteger(volume.upper) && volume.lower>=0 && volume.upper>=volume.lower ? `Estimativa protegida: [${volume.lower}, ${volume.upper}] conversas` : state(volume);
  if (volume?.state==='interval' && volume.limited_utility===true) volumeText += '; utilidade limitada para interpretação gerencial; não permite concluir crescimento, queda ou desempenho.';
  const intensity = data.utilization?.question_intensity;
  const fields = ['one_question_bp','two_to_four_bp','five_plus_bp'];
  const intensityText = intensity?.state==='estimate' && fields.every(k=>bp(intensity[k])) && fields.reduce((n,k)=>n+intensity[k],0)===10000 ? `1 pergunta: ${intensity.one_question_bp/100}%; 2–4: ${intensity.two_to_four_bp/100}%; 5 ou mais: ${intensity.five_plus_bp/100}%` : state(intensity);
  group(`Utilização · coorte ${data.cohort_month}`, [['Conversas iniciadas',volumeText],['Intensidade de perguntas por conversa',intensityText]]);
  const fallback = data.conversation_fallback;
  let rate = fallback?.state==='interval' && bp(fallback.lower_bp) && bp(fallback.upper_bp) && fallback.upper_bp>=fallback.lower_bp ? `Intervalo protegido: [${fallback.lower_bp/100}%, ${fallback.upper_bp/100}%]; largura real: ${(fallback.upper_bp-fallback.lower_bp)/100} pp. Meta probabilística: 95% dos intervalos com até 15 pp sob as premissas de volume e respostas do estudo; larguras maiores permanecem visíveis.` : state(fallback);
  if (fallback?.state==='interval' && fallback.lower_bp===0 && fallback.upper_bp===10000) rate += ' Intervalo não informativo. A cobertura se refere a uma taxa definida; sem conversas respondidas a taxa é indefinida, e o intervalo não comprova a existência de respostas.';
  group(`Fallback · ${data.quarter}`, [['Conversas respondidas com ao menos um fallback',rate]]);
  group(`Conhecimento · ${data.quarter}`, [['Tipos de lacunas recorrentes',state(data.knowledge_gaps)]]);
  const month = doc.getElementById('analytics-month');
  if (month && /^\d{4}-\d{2}$/.test(data.cohort_month)) month.value = data.cohort_month;
  const feedback = data.feedback;
  const percent = rate => rate === null || !Number.isFinite(rate) ? '—' : `${new Intl.NumberFormat('pt-BR', {style: 'percent', maximumFractionDigits: 2}).format(rate)} de ${feedback.total} avaliações`;
  if (feedback) group(`Feedback exato · ${data.feedback_month}`, [['Avaliações recebidas',feedback.total],['Avaliações positivas',feedback.positive],['Avaliações negativas',feedback.negative],['Proporção positiva',percent(feedback.positive_rate)],['Proporção negativa',percent(feedback.negative_rate)]]);
  doc.getElementById('analytics-empty').textContent = feedback?.total === 0 ? 'Sem avaliações no mês' : '';
  doc.getElementById('analytics-window').textContent=`Coorte UTC ${data.cohort_month}; fallback e temas: ${data.quarter}. Feedback: estado atual no mês ${data.feedback_month}.`;
  doc.getElementById('analytics-publication').textContent='Contrato v5; produção bloqueada. F: cobertura de pelo menos 95% condicional à publicação por H independente, para taxa definida entre conversas respondidas nos 7 dias decorridos a partir da primeira pergunta, com fim exclusivo. Intervalos amplos indicam utilidade limitada; não garantem precisão máxima de 15 pp. T permanece bloqueada sem certificação humana e aprovação de domínio. Intervalos e estados não dão acesso a dados brutos. Feedback exato fica fora da garantia DP.';
}
