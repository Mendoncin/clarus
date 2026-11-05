// Proposed v5 presentation. The default panel continues requesting v4 until approval.
export function renderCohortReport(doc, data) {
  const root = doc.getElementById('analytics-metrics');
  root.replaceChildren();
  const states = {not_published:'Publicação pendente',not_consolidated:'Período não consolidado',withheld_by_policy:'Divulgação bloqueada pela política',insufficient_protected_evidence:'Evidência protegida insuficiente',classification_unavailable:'Classificação indisponível'};
  const state = x => states[x?.state] || 'Indicador indisponível';
  const element = (tag, text) => {const node=doc.createElement(tag);node.textContent=String(text);return node;};
  const group = (title, entries) => {const card=element('article','');card.append(element('h2',title));const list=element('dl','');for(const [name,value] of entries)list.append(element('dt',name),element('dd',value));card.append(list);root.append(card);};
  const bp = x => Number.isInteger(x) && x>=0 && x<=10000;
  const volume = data.utilization?.conversations_started;
  const volumeText = volume?.state==='interval' && Number.isSafeInteger(volume.lower) && Number.isSafeInteger(volume.upper) && volume.lower>=0 && volume.upper>=volume.lower ? `Estimativa protegida: [${volume.lower}, ${volume.upper}] conversas` : state(volume);
  const intensity = data.utilization?.question_intensity;
  const fields = ['one_question_bp','two_to_four_bp','five_plus_bp'];
  const intensityText = intensity?.state==='estimate' && fields.every(k=>bp(intensity[k])) && fields.reduce((n,k)=>n+intensity[k],0)===10000 ? `1 pergunta: ${intensity.one_question_bp/100}%; 2–4: ${intensity.two_to_four_bp/100}%; 5 ou mais: ${intensity.five_plus_bp/100}%` : state(intensity);
  group(`Utilização · coorte ${data.cohort_month}`, [['Conversas iniciadas',volumeText],['Intensidade de perguntas por conversa',intensityText]]);
  const fallback = data.conversation_fallback;
  const rate = fallback?.state==='interval' && bp(fallback.lower_bp) && bp(fallback.upper_bp) && fallback.upper_bp>=fallback.lower_bp && fallback.upper_bp-fallback.lower_bp<=1500 ? `Intervalo protegido: [${fallback.lower_bp/100}%, ${fallback.upper_bp/100}%]` : state(fallback);
  group(`Fallback · ${data.quarter}`, [['Conversas respondidas com ao menos um fallback',rate]]);
  group(`Conhecimento · ${data.quarter}`, [['Temas trimestrais',state(data.knowledge_gaps)]]);
  const feedback = data.feedback;
  if (feedback) group(`Feedback · ${data.feedback_month}`, [['Avaliações recebidas',feedback.total],['Avaliações positivas',feedback.positive],['Avaliações negativas',feedback.negative]]);
  doc.getElementById('analytics-window').textContent=`Coorte UTC ${data.cohort_month}; fallback e temas: ${data.quarter}. Feedback: estado atual no mês ${data.feedback_month}.`;
  doc.getElementById('analytics-publication').textContent='Contrato v5 proposto; divulgação sujeita a aprovação. Cobertura dos intervalos é incondicional, não uma garantia para cada intervalo divulgado.';
}
