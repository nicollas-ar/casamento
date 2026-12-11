// Uma foto por envio: escolhe da galeria, confere a prévia e envia.
const form = document.querySelector('#upload-form');
const gallery = document.querySelector('#photos');
const selected = document.querySelector('#selected');
const previews = document.querySelector('#previews');
const submit = document.querySelector('#submit');
const feedback = document.querySelector('#feedback');
let chosen = null;
let url = null;

// Teclado: Enter/Espaço no botão da galeria abre o seletor
document.querySelectorAll('.pick').forEach((label) => {
  label.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      document.getElementById(label.htmlFor).click();
    }
  });
});

function setFeedback(text, kind) {
  feedback.textContent = text || '';
  feedback.className = kind || '';
}

function render() {
  if (url) URL.revokeObjectURL(url);
  url = null;
  previews.replaceChildren();
  if (chosen) {
    const wrap = document.createElement('div');
    wrap.className = 'thumb';
    const img = document.createElement('img');
    url = URL.createObjectURL(chosen);
    img.src = url;
    img.alt = 'Prévia da foto escolhida';
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'remove';
    remove.setAttribute('aria-label', 'Tirar esta foto');
    remove.textContent = '✕';
    remove.addEventListener('click', () => {
      chosen = null;
      setFeedback('');
      render();
    });
    wrap.append(img, remove);
    previews.append(wrap);
  }
  selected.textContent = chosen ? 'Foto escolhida. Toque em Enviar foto.' : 'Nenhuma foto escolhida ainda';
  submit.disabled = !chosen;
}

gallery.addEventListener('change', () => {
  const photo = Array.from(gallery.files || []).find((f) => f.type.startsWith('image/'));
  gallery.value = '';
  if (!photo) return;
  setFeedback('');
  chosen = photo;
  render();
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!chosen) return;
  submit.disabled = true;
  submit.textContent = 'Enviando foto...';
  setFeedback('Não feche esta página até terminar o envio.');
  const data = new FormData();
  data.append('fotos', chosen, chosen.name || 'foto.jpg');
  try {
    const response = await fetch(form.action, {method: 'POST', body: data});
    const result = await response.json();
    if (!response.ok) {
      const err = new Error(result.error || 'Não deu para enviar.');
      err.friendly = true;
      throw err;
    }
    chosen = null;
    render();
    setFeedback('Foto enviada para o álbum. Obrigado e Deus lhe pague! Pode mandar a próxima.', 'success');
  } catch (error) {
    render();
    setFeedback(error.friendly ? error.message : 'Não deu para enviar agora. Confira a internet e toque em Enviar foto de novo.', 'error');
  } finally {
    submit.textContent = 'Enviar foto';
    submit.disabled = !chosen;
  }
});
