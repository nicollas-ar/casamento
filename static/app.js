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

// Reduz a foto no próprio celular (até 2560 px, JPEG) antes de enviar:
// o envio fica rápido mesmo com internet fraca e o servidor quase não trabalha.
const MAX_LADO = 2560;

function abrirImagem(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const src = URL.createObjectURL(file);
    img.onload = () => { URL.revokeObjectURL(src); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(src); reject(new Error('imagem')); };
    img.src = src;
  });
}

async function reduzirFoto(file) {
  try {
    // <img> já aplica a rotação da foto (EXIF) nos navegadores atuais
    const img = await abrirImagem(file);
    const w = img.naturalWidth;
    const h = img.naturalHeight;
    const escala = Math.min(1, MAX_LADO / Math.max(w, h));
    if (escala === 1 && file.type === 'image/jpeg' && file.size <= 3 * 1024 * 1024) return file;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(w * escala);
    canvas.height = Math.round(h * escala);
    const ctx = canvas.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.86));
    canvas.width = canvas.height = 0; // libera a memória do celular
    return blob && blob.size > 0 ? blob : file;
  } catch (e) {
    return file; // se o navegador não conseguir, manda a original e o servidor reduz
  }
}

const esperar = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Envia com até 3 tentativas quando o servidor está cheio (503/429) ou demorou demais
async function enviarFoto(foto) {
  for (let tentativa = 1; ; tentativa++) {
    const data = new FormData();
    data.append('fotos', foto, 'foto.jpg');
    const controle = new AbortController();
    const prazo = setTimeout(() => controle.abort(), 90000);
    let response;
    try {
      response = await fetch(form.action, {method: 'POST', body: data, signal: controle.signal});
    } finally {
      clearTimeout(prazo);
    }
    let result = {};
    try { result = await response.json(); } catch (e) { /* resposta sem JSON */ }
    const cheio = response.status === 503 || response.status === 429;
    if (cheio && tentativa < 3) {
      setFeedback('Muita gente enviando agora. Tentando de novo...');
      await esperar(3000 * tentativa + Math.random() * 2000);
      continue;
    }
    if (!response.ok) {
      const err = new Error(result.error || 'Não deu para enviar. Toque em Enviar foto de novo.');
      err.friendly = true;
      throw err;
    }
    return result;
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!chosen) return;
  submit.disabled = true;
  submit.textContent = 'Enviando foto...';
  setFeedback('Preparando a foto...');
  try {
    const foto = await reduzirFoto(chosen);
    setFeedback('Não feche esta página até terminar o envio.');
    await enviarFoto(foto);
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
