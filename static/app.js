const MAX = 2;
const form = document.querySelector('#upload-form');
const gallery = document.querySelector('#photos');
const camera = document.querySelector('#camera');
const selected = document.querySelector('#selected');
const previews = document.querySelector('#previews');
const submit = document.querySelector('#submit');
const feedback = document.querySelector('#feedback');
let chosen = [];
let urls = [];

function setFeedback(text, kind) {
  feedback.textContent = text || '';
  feedback.className = kind || '';
}

function render() {
  urls.forEach(URL.revokeObjectURL);
  urls = [];
  previews.replaceChildren();
  chosen.forEach((photo, index) => {
    const wrap = document.createElement('div');
    wrap.className = 'thumb';
    const img = document.createElement('img');
    const url = URL.createObjectURL(photo);
    urls.push(url);
    img.src = url;
    img.alt = 'Prévia da foto ' + (index + 1);
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'remove';
    remove.setAttribute('aria-label', 'Remover foto ' + (index + 1));
    remove.textContent = '✕';
    remove.addEventListener('click', () => {
      chosen.splice(index, 1);
      setFeedback('');
      render();
    });
    wrap.append(img, remove);
    previews.append(wrap);
  });
  selected.textContent = chosen.length ? chosen.length + ' foto(s) selecionada(s)' : 'Nenhuma foto selecionada';
  submit.disabled = !chosen.length;
}

// Galeria: substitui a seleção pelas fotos escolhidas (até MAX)
gallery.addEventListener('change', () => {
  const photos = Array.from(gallery.files || []).filter((f) => f.type.startsWith('image/'));
  gallery.value = '';
  if (!photos.length) return;
  setFeedback('');
  if (photos.length > MAX) setFeedback('Selecione no máximo ' + MAX + ' fotos por vez. Ficaram as ' + MAX + ' primeiras.', 'error');
  chosen = photos.slice(0, MAX);
  render();
});

// Câmera: cada foto tirada entra na seleção (até MAX)
camera.addEventListener('change', () => {
  const photo = camera.files && camera.files[0];
  camera.value = '';
  if (!photo) return;
  if (chosen.length >= MAX) {
    setFeedback('Já tem ' + MAX + ' fotos escolhidas. Envie estas primeiro ou remova uma.', 'error');
    return;
  }
  setFeedback('');
  chosen.push(photo);
  render();
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!chosen.length) return;
  submit.disabled = true;
  submit.textContent = 'Enviando fotos...';
  setFeedback('Não feche esta página até terminar o envio.');
  const data = new FormData();
  chosen.forEach((photo, i) => data.append('fotos', photo, photo.name || 'foto-' + (i + 1) + '.jpg'));
  try {
    const response = await fetch(form.action, {method: 'POST', body: data});
    const result = await response.json();
    if (!response.ok) {
      const detail = result.enviados ? ' ' + result.enviados + ' foto(s) já foram salvas.' : '';
      if (result.enviados) chosen = chosen.slice(result.enviados);
      throw new Error((result.error || 'Falha ao enviar.') + detail);
    }
    chosen = [];
    render();
    setFeedback('♥ ' + result.enviados + ' foto(s) enviadas com sucesso! Obrigado por compartilhar.', 'success');
  } catch (error) {
    render();
    setFeedback(error.message || 'Erro de conexão. Tente novamente.', 'error');
  } finally {
    submit.innerHTML = 'Enviar minhas fotos <span>↗</span>';
    submit.disabled = !chosen.length;
  }
});
