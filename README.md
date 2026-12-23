# NEXORA BOT — NEXORA OFERTAS
Inteligência em ofertas. MVP gratuito em Python: cadastro de produtos, validação de preço/cupom/disponibilidade/atualidade, score de qualidade, anti-duplicidade, gerador de descrição, publicação Telegram com dry run e limite diário, comandos administrativos, SQLite.
## Rodar
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env  # preencher token/canal/admins; nunca commitar .env
.venv/bin/python -m app.main
.venv/bin/python -m pytest -q
## Integrações
Mercado Livre, Shopee e AliExpress estão como adaptadores desativados: exigem credenciais/aprovação nos programas oficiais de afiliados/API. Sem scraping nem endpoints privados. O sistema funciona sem eles, recebendo produtos de fontes autorizadas.
## Comandos
/start /status /ofertas /fontes /pausar /retomar /estatisticas /ajuda
## Limitações
Sem credenciais reais, nenhuma publicação real ou busca em marketplace foi executada; dry run é o padrão. Próxima etapa: criar bot no BotFather e canal NEXORA OFERTAS pelo titular, aprovar contas de afiliado e conectar as APIs oficiais.

## Etapa 02
Config centralizada em app/config.py carregando .env antes do uso; polling oficial getUpdates em app/telegram_bot.py com offset e reconexão progressiva; pausa persistida no SQLite e respeitada pelo Publisher; APScheduler em app/scheduler/jobs.py registrando ausência de fontes habilitadas. DRY_RUN=true é o padrão; nenhuma publicação real de ofertas nesta etapa. Testes de Telegram são mocks, não conexão real.
