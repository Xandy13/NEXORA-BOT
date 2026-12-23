from datetime import datetime,timezone,timedelta
from unittest.mock import Mock,patch
import requests, pytest
from app.models import Product
from app.database.repository import Repo
from app.engine.validators import validate,score
from app.intelligence.description_generator import describe
from app.publisher.telegram import Publisher
from app.admin.commands import handle
def prod(**kw):
    d=dict(name="Fone X",price=99.9,previous_price=149.9,store="Shopee",url="https://exemplo.com/p",affiliate_url="https://exemplo.com/aff")
    d.update(kw);return Product(**d)
def test_banco_sem_diretorio(tmp_path):
    r=Repo(str(tmp_path/"novo/sub/t.db"));assert r.add_product(prod())
def test_duplicidade_e_historico(tmp_path):
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod());assert r.add_product(prod()) is None
    r.update_price(pid,89.9);assert r.price_history(pid)==[99.9,89.9]
def test_oferta_upsert(tmp_path):
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod());r.upsert_offer(pid,80,True);r.upsert_offer(pid,90,True)
    assert r.get_offer(pid)["score"]==90
def test_datas_e_url():
    assert validate(prod(updated_at=datetime.now()))==[]  # sem fuso
    assert validate(prod(updated_at=datetime.now(timezone.utc)))==[]
    assert "URL inválida" in validate(prod(url="javascript:x"))
    assert validate(prod(updated_at=datetime.now(timezone.utc)-timedelta(days=2)))
def test_cupom_indisponivel_score():
    p=prod(coupon="X",coupon_expires=datetime.now(timezone.utc)-timedelta(days=1))
    assert "cupom vencido" in validate(p) and score(p)==0
    assert score(prod(available=False))==0 and score(prod())>=70
def test_descricao(): assert "afiliado" in describe(prod())
def _pub(tmp_path,monkeypatch,dry="false",token="t",channel="@c"):
    monkeypatch.setenv("DRY_RUN",dry);monkeypatch.setenv("TELEGRAM_BOT_TOKEN",token);monkeypatch.setenv("TELEGRAM_CHANNEL_ID",channel)
    r=Repo(str(tmp_path/"t.db"));return Publisher(r),r,r.add_product(prod())
def test_telegram_ok_false(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":False,"description":"no"})):
        assert not pub.publish(pid,"oi")[0] and r.stats()["publications"]==0
def test_telegram_ok_true(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})):
        assert pub.publish(pid,"oi")[0] and r.stats()["publications"]==1
def test_sem_credenciais(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch,token="",channel="");assert not pub.publish(pid,"oi")[0]
def test_timeout(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",side_effect=requests.Timeout): assert pub.publish(pid,"oi")[0] is False
def test_dry_run(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch,dry="true");ok,msg=pub.publish(pid,"oi");assert ok and "DRY RUN" in msg
def test_limite_diario(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch);pub.daily_limit=0;assert not pub.publish(pid,"oi")[0]
def test_admin(tmp_path,monkeypatch):
    monkeypatch.setenv("ADMIN_USER_IDS","42");r=Repo(str(tmp_path/"t.db"));s={"paused":False}
    assert "sem permissão" in handle("/pausar",r,s,user_id=7) and not s["paused"]
    assert "pausadas" in handle("/pausar",r,s,user_id=42) and r.paused
    assert "desconhecido" in handle("/xyz",r,s,user_id=42)

def test_pausa_persistente_bloqueia(tmp_path,monkeypatch):
    monkeypatch.setenv("DRY_RUN","true");r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod());r.set_paused(True)
    assert Repo(str(tmp_path/"t.db")).paused and not Publisher(r).publish(pid,"oi")[0]
def test_preco_negativo_nan(tmp_path):
    import math
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    for v in [-1,0,math.nan,math.inf]:
        try: r.update_price(pid,v);assert False
        except ValueError: pass
    assert r.price_history(pid)==[99.9]
def test_telegram_json_null(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:None)):
        assert not pub.publish(pid,"oi")[0]
def test_config_env_subprocesso(tmp_path):
    import subprocess,os,sys
    (tmp_path/".env").write_text("DAILY_LIMIT=7\nDRY_RUN=true\nDATABASE_PATH="+str(tmp_path/"x.db")+"\n")
    proc=subprocess.Popen([sys.executable,"-m","app.main"],cwd=tmp_path,env={**os.environ,"PYTHONPATH":os.getcwd()},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    import time;time.sleep(2);assert proc.poll() is None  # processo permanece ativo
    proc.terminate();out=proc.communicate(timeout=10)[0]
    assert "limite= 7" in out, out
def test_polling_offset_e_admin(tmp_path,monkeypatch):
    from app.config import load_config
    from app.telegram_bot import TelegramBot
    monkeypatch.setenv("ADMIN_USER_IDS","42");monkeypatch.setenv("TELEGRAM_BOT_TOKEN","t")
    cfg=load_config(str(tmp_path/"sem.env"));r=Repo(str(tmp_path/"t.db"))
    sent=[]
    class S:
        def post(self,url,json,timeout):
            sent.append(json);return Mock(json=lambda:{"ok":True,"result":[]})
    bot=TelegramBot(cfg,r,session=S())
    bot.process({"update_id":5,"message":{"text":"/pausar","from":{"id":7},"chat":{"id":1}}})
    assert not r.paused and bot.offset==6
    bot.process({"update_id":6,"message":{"text":"/pausar","from":{"id":42},"chat":{"id":1}}})
    assert r.paused
def test_agendador(tmp_path,monkeypatch):
    from app.config import load_config
    from app.scheduler.jobs import make_scheduler
    cfg=load_config(str(tmp_path/"sem.env"));r=Repo(str(tmp_path/"t.db"));s=make_scheduler(cfg,r);s.start();s.shutdown(wait=False)

def test_offset_sem_comando(tmp_path,monkeypatch):
    from app.config import load_config
    from app.telegram_bot import TelegramBot
    cfg=load_config(str(tmp_path/"x.env"));bot=TelegramBot(cfg,Repo(str(tmp_path/"t.db")))
    bot.process({"update_id":10});bot.process({"update_id":11,"message":{"text":"oi"}})
    assert bot.offset==12
def test_reserva_concorrente(tmp_path):
    path=str(tmp_path/"t.db");r1=Repo(path);pid=r1.add_product(prod());pid2=r1.add_product(prod(url="https://exemplo.com/q",affiliate_url="https://exemplo.com/a2"))
    r2=Repo(path)
    assert r1.reserve(pid,"@c",1) is not None and r2.reserve(pid2,"@c",1) is None
def test_fuso_fortaleza(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    r=Repo(str(tmp_path/"t.db"));assert r.today()==datetime.now(ZoneInfo("America/Fortaleza")).date().isoformat()
