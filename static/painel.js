// Painel para TV: passa as fotos enviadas, mistura as mais novas com aleatórias
// e a cada 2 minutos mostra o convite com o QR code.
(function () {
  'use strict';

  var FOTO_MS = 9000;            // quanto tempo cada foto fica na tela
  var CONVITE_A_CADA_MS = 120000; // convite a cada 2 minutos
  var CONVITE_MS = 20000;        // quanto tempo o convite fica na tela
  var LISTA_A_CADA_MS = 45000;   // de quanto em quanto tempo procura fotos novas
  var RECENTES = 15;             // quantas das mais novas entram no rodízio de "últimas"

  var body = document.body;
  var listaUrl = body.getAttribute('data-lista');
  var fotoUrlBase = body.getAttribute('data-foto');
  var slides = document.querySelectorAll('.slide');
  var badge = document.getElementById('badge');
  var invite = document.getElementById('invite');
  var hint = document.getElementById('hint');

  var todas = [];       // ids, do mais novo para o mais antigo
  var conhecidas = {};  // ids já vistos na lista
  var novas = [];       // chegaram depois que o painel abriu: passam na frente
  var historico = [];   // últimas mostradas, para não repetir logo
  var primeiraLista = true;
  var passo = 0;
  var indiceRecente = 0;
  var ativo = 0;
  var ultimoConvite = 0;

  // Unidade de medida: 1/100 da altura de uma área 16:9 que cabe na tela
  function medir() {
    var u = Math.min(window.innerHeight, window.innerWidth * 9 / 16) / 100;
    document.documentElement.style.setProperty('--u', u + 'px');
  }
  medir();
  window.addEventListener('resize', medir);

  function fotoUrl(id) {
    return fotoUrlBase.replace('/foto/ID', '/foto/' + encodeURIComponent(id));
  }

  function esperar(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  function atualizarLista() {
    return fetch(listaUrl, { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('lista ' + r.status); return r.json(); })
      .then(function (dados) {
        var ids = (dados.fotos || []).map(function (f) { return f.id; });
        var existe = {};
        ids.forEach(function (id) { existe[id] = true; });
        if (!primeiraLista) {
          // As novas entram na fila da mais antiga para a mais nova
          ids.filter(function (id) { return !conhecidas[id]; }).reverse()
            .forEach(function (id) { novas.push(id); });
        }
        ids.forEach(function (id) { conhecidas[id] = true; });
        // Foto apagada do Drive sai do painel
        novas = novas.filter(function (id) { return existe[id]; });
        historico = historico.filter(function (id) { return existe[id]; });
        todas = ids;
        primeiraLista = false;
      })
      .catch(function () { /* sem internet ou Drive fora: segue com o que já tem */ });
  }

  function escolher() {
    if (novas.length) return { id: novas.shift(), nova: true };
    if (!todas.length) return null;
    passo += 1;
    if (passo % 2 === 0) {
      var recentes = todas.slice(0, RECENTES);
      var id = recentes[indiceRecente % recentes.length];
      indiceRecente += 1;
      return { id: id, nova: false };
    }
    var limite = Math.min(20, todas.length - 1);
    var escolhido = todas[0];
    for (var tentativa = 0; tentativa < 25; tentativa++) {
      escolhido = todas[Math.floor(Math.random() * todas.length)];
      if (historico.indexOf(escolhido) === -1 || tentativa === 24) break;
    }
    historico.push(escolhido);
    while (historico.length > limite) historico.shift();
    return { id: escolhido, nova: false };
  }

  function carregar(url) {
    return new Promise(function (resolve, reject) {
      var img = new Image();
      var tempo = setTimeout(function () { reject(new Error('demorou')); }, 25000);
      img.onload = function () { clearTimeout(tempo); resolve(url); };
      img.onerror = function () { clearTimeout(tempo); reject(new Error('erro')); };
      img.src = url;
    });
  }

  function mostrar(foto, url) {
    var proximo = slides[1 - ativo];
    proximo.querySelector('.slide-bg').src = url;
    proximo.querySelector('.slide-photo').src = url;
    proximo.classList.add('on');
    slides[ativo].classList.remove('on');
    ativo = 1 - ativo;
    badge.classList.toggle('on', foto.nova);
  }

  function mostrarConvite() {
    badge.classList.remove('on');
    invite.classList.add('on');
    return esperar(CONVITE_MS).then(function aindaSemFotos() {
      // Sem nenhuma foto ainda: o convite continua na tela
      if (!todas.length) return esperar(10000).then(aindaSemFotos);
      invite.classList.remove('on');
      ultimoConvite = Date.now();
    });
  }

  // Escolhe a próxima foto e já começa a baixar
  function prepararProxima() {
    var foto = escolher();
    if (!foto) return null;
    var url = fotoUrl(foto.id);
    return { foto: foto, url: url, pronta: carregar(url).then(function () { return true; }, function () { return false; }) };
  }

  function ciclo(proxima) {
    var etapa = Promise.resolve();
    if (!todas.length || Date.now() - ultimoConvite >= CONVITE_A_CADA_MS) etapa = mostrarConvite();
    etapa.then(function () {
      var atual = proxima || prepararProxima();
      if (!atual) return esperar(5000).then(function () { return null; });
      return atual.pronta.then(function (ok) {
        if (!ok) return esperar(2000).then(function () { return null; });
        mostrar(atual.foto, atual.url);
        // Baixa a seguinte enquanto esta está na tela: a troca é sempre instantânea
        var seguinte = prepararProxima();
        return esperar(FOTO_MS).then(function () { return seguinte; });
      });
    }).then(ciclo, function () { setTimeout(function () { ciclo(null); }, 5000); });
  }

  // Abre com o convite enquanto busca as fotos por trás
  atualizarLista().then(ciclo);
  setInterval(atualizarLista, LISTA_A_CADA_MS);

  // Tela cheia com um clique; esconde o cursor parado; mantém a tela acesa
  function telaCheia() {
    var el = document.documentElement;
    var pedir = el.requestFullscreen || el.webkitRequestFullscreen;
    if (pedir && !(document.fullscreenElement || document.webkitFullscreenElement)) {
      try { var p = pedir.call(el); if (p && p.catch) p.catch(function () {}); } catch (e) { /* sem tela cheia */ }
    }
    hint.classList.add('off');
  }
  document.addEventListener('click', telaCheia);
  document.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') telaCheia(); });
  setTimeout(function () { hint.classList.add('off'); }, 12000);

  var parado;
  function mexeu() {
    body.classList.remove('idle');
    clearTimeout(parado);
    parado = setTimeout(function () { body.classList.add('idle'); }, 3000);
  }
  document.addEventListener('mousemove', mexeu);
  mexeu();

  function manterAcesa() {
    if (!('wakeLock' in navigator) || document.visibilityState !== 'visible') return;
    navigator.wakeLock.request('screen').catch(function () {});
  }
  document.addEventListener('visibilitychange', manterAcesa);
  manterAcesa();
})();
