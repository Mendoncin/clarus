// Referrer-Policy stays no-referrer. Fetch's CORS mode supplies the real same-origin
// Origin header; a navigation form POST under that policy may send Origin:null.
// This does not relax Django's Origin/CSRF checks or contact any external origin.
export function installActivation(doc = document, fetchImpl = globalThis.fetch, navigate = path => location.assign(path)) {
  const form = doc.getElementById('activation-form');
  if (!form) return;
  let saving = false;
  form.addEventListener('submit', async event => {
    event.preventDefault(); if (saving) return; saving = true;
    const status = doc.getElementById('activation-status'), errors = doc.getElementById('activation-errors');
    const submit = form.querySelector('button[type="submit"]');
    submit.setAttribute('aria-disabled', 'true'); status.textContent = 'Definindo senha…'; errors.replaceChildren();
    const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 30000);
    try {
      const response = await fetchImpl(location.pathname, {method:'POST', mode:'cors', credentials:'same-origin', headers:{Accept:'application/json', 'X-CSRFToken': form.elements.csrfmiddlewaretoken.value}, body:new FormData(form), signal:abort.signal});
      let data; try {data = await response.json();} catch {data=null;}
      if (response.ok && data?.activated === true) {navigate('/login/'); return;}
      if (response.status === 400 && data?.errors && typeof data.errors === 'object') {
        for (const messages of Object.values(data.errors)) for (const message of Array.isArray(messages) ? messages : []) {
          if (typeof message !== 'string') continue;
          const node = doc.createElement('p'); node.textContent = message; errors.append(node);
        }
      } else errors.textContent = response.status === 403 ? 'Não foi possível validar a proteção do formulário. Atualize a página.' : 'Convite inválido, expirado ou resultado não confirmado. Tente entrar no login se já enviou uma senha; caso necessário, solicite novo convite.';
      status.textContent = '';
    } catch {
      errors.textContent = 'Resultado não confirmado. Tente entrar no login antes de repetir a definição de senha. Nenhuma tentativa automática foi feita.'; status.textContent = '';
    } finally {clearTimeout(timer); saving=false; submit.setAttribute('aria-disabled','false');}
  });
}
if (typeof document !== 'undefined') installActivation();
