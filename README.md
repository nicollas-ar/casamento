# Álbum de casamento — Flask + Google Drive

Site para convidados enviarem fotos por celular, diretamente para uma pasta privada do Google Drive. Sem banco de dados. Aceita JPG, PNG e WebP, uma imagem por envio e 16 MB por requisição.

## Passo 1 — Google Drive

1. Acesse https://console.cloud.google.com e crie um projeto.
2. Ative a **Google Drive API**.
3. Abra **Google Auth Platform** e configure a tela de consentimento OAuth. Se estiver no modo Testing, adicione seu endereço Google em **Test users**.
4. Em **Clients**, crie um cliente OAuth do tipo **Desktop app / Aplicativo para computador** e baixe o JSON. Renomeie para **credentials.json** e coloque na pasta local do projeto. Ele está no .gitignore: **não o publique**.
5. No computador, instale as dependências: `pip install -r requirements.txt`
6. Execute: `python obter_token.py`
7. Autorize com a conta Google que vai receber as fotos. O script já cria a pasta **Fotos do Casamento** e mostra os quatro valores para preencher no Render:
   - GOOGLE_CLIENT_ID
   - GOOGLE_CLIENT_SECRET
   - GOOGLE_REFRESH_TOKEN
   - GOOGLE_DRIVE_FOLDER_ID

**Nunca envie tokens ou segredos em mensagens ou ao GitHub.** Se o app OAuth estiver em modo Testing (External), o refresh token pode expirar em 7 dias. Teste a autorização perto do evento e revise os requisitos de publicação do Google. A pasta é criada pelo próprio aplicativo para funcionar com o escopo limitado drive.file.

## Passo 2 — Render

1. Entre em https://dashboard.render.com > **New > Web Service** e conecte **nicollas-ar/casamento**, branch **main**. Alternativamente, use **New > Blueprint**, que lê o arquivo render.yaml.
2. Configure Runtime **Python**, Build Command `pip install -r requirements.txt`, Start Command `gunicorn app:app` (as demais opções ficam no arquivo gunicorn.conf.py).
3. Em **Environment**, defina os 4 valores que o script mostrou no passo 1. Defina também:
   - SECRET_KEY: uma string aleatória longa
   - COUPLE_NAMES: nomes dos noivos
   - WEDDING_DATE: data do evento
   - WEDDING_HEADING: frase de destaque (opcional)
4. Clique em **Deploy**. Teste a rota `/saude`, depois envie uma foto e confira se apareceu na pasta Drive. A rota de saúde verifica o Flask, **não** a conexão com o Drive.

## Fotos do casal

Coloque até 2 fotos do casal (JPG, PNG ou WebP) na pasta `static/casal/`. Elas aparecem no topo da página em ordem alfabética. Sem fotos nessa pasta, o topo mostra só os nomes e a data.

## Painel para a TV

Abra `/painel` (por exemplo `https://casamento-danilo-e-julia.onrender.com/painel`) no navegador ligado à TV e clique na tela para abrir em tela cheia.

- Passa as fotos enviadas, alternando entre as mais novas e fotos aleatórias. Cada foto fica 9 segundos.
- Foto que acabou de chegar passa na frente das outras, com a etiqueta "Acabou de chegar". Ela aparece no painel em até 1 minuto e pouco.
- A cada 2 minutos aparece o convite com o QR code por 20 segundos. Enquanto não houver nenhuma foto, o convite fica fixo.
- Para tirar uma foto do painel, apague-a da pasta no Google Drive. Ela some em até 1 minuto.
- O servidor baixa cada foto do Drive uma única vez, reduzida para 1920 px, e a TV guarda as fotos no próprio cache.
- Opcional: defina `PAINEL_CHAVE` no Render para o painel só abrir com `/painel?chave=<valor>`.
- O QR code do convite fica em `static/qr-site.svg` e aponta para `https://casamento-danilo-e-julia.onrender.com`. Se o endereço do site mudar, gere um novo QR code para esse arquivo.

## Desempenho no dia da festa

- O celular reduz a foto para até 2560 px antes de enviar. O envio fica rápido mesmo com internet fraca e o servidor só repassa a foto para o Drive.
- O gunicorn roda 2 processos com 4 threads cada (gunicorn.conf.py): até 8 pessoas enviando ao mesmo tempo, e quem tem internet lenta não trava o site para os outros.
- Só 1 foto grande é reprocessada por vez em cada processo (`MAX_PROCESSAMENTOS`). Se lotar, o servidor responde "ocupado" e o celular tenta de novo sozinho em alguns segundos.
- A conexão com o Drive é reaproveitada entre envios, e o Drive tenta de novo sozinho quando pede para esperar.

## Executar localmente

Depois de configurar as variáveis de ambiente, rode `python app.py` e acesse http://localhost:5000. O site abre mesmo sem as credenciais, mas o envio só funciona quando o Drive estiver configurado.

## Observações importantes

- A instância gratuita do Render pode adormecer por inatividade. A rota `/saude` não impede essa suspensão.
- O formulário público não exige login. Divulgue o link apenas aos convidados, monitore uploads e adicione rate limiting/moderação para grandes eventos.
- Não são salvas fotos no disco do Render. Faça backup das imagens após o evento.
- Teste um envio real de ponta a ponta antes de imprimir os QR Codes.
