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

def test_concorrencia_real_threads(tmp_path):
    import threading
    path=str(tmp_path/"t.db");r=Repo(path)
    pids=[r.add_product(prod(url=f"https://exemplo.com/{i}",affiliate_url=f"https://exemplo.com/a{i}")) for i in range(2)]
    for _ in range(5):
        # limpa reservas entre rodadas
        r.db.execute("DELETE FROM reservations");r.db.commit()
        results=[];barrier=threading.Barrier(2)
        def go(pid):
            try:
                repo=Repo(path);barrier.wait();results.append(repo.reserve(pid,"@c",1))
            except Exception as e: results.append(e)
        ts=[threading.Thread(target=go,args=(p,)) for p in pids]
        [t.start() for t in ts];[t.join(timeout=10) for t in ts];assert not any(t.is_alive() for t in ts)
        assert len(results)==2 and not any(isinstance(x,Exception) for x in results) and sum(x is not None for x in results)==1 and r.count_today()==1
def test_failed_libera_unknown_ocupa(tmp_path):
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    rid=r.reserve(pid,"@c",1);r.set_reservation(rid,"FAILED")
    assert r.count_today()==0 and r.reserve(pid,"@c",1) is not None
    r.set_reservation(rid,"UNKNOWN");assert r.count_today()==1
def test_fuso_virada(tmp_path):
    from datetime import datetime,timezone
    r=Repo(str(tmp_path/"t.db"))
    # 02:30 UTC = 23:30 do dia anterior em Fortaleza
    assert r.today(now=datetime(2026,12,24,2,30,tzinfo=timezone.utc))=="2026-12-23"
    assert r.today(now=datetime(2026,12,24,3,30,tzinfo=timezone.utc))=="2026-12-24"

def test_transporte_unknown_e_rejeicao_failed(tmp_path,monkeypatch):
    import requests as rq
    for exc in [rq.Timeout,rq.ConnectionError]:
        pub,r,pid=_pub(tmp_path,monkeypatch)
        with patch("app.publisher.telegram.requests.post",side_effect=exc):
            assert not pub.publish(pid,"oi")[0]
        assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="UNKNOWN"
        r.db.execute("DELETE FROM reservations");r.db.execute("DELETE FROM offers");r.db.execute("DELETE FROM price_history");r.db.execute("DELETE FROM products");r.db.commit()
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":False,"description":"no"})):
        assert not pub.publish(pid,"oi")[0]
    assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="FAILED"
def test_reserva_virada_dia(tmp_path):
    from datetime import datetime,timezone
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    antes=datetime(2026,12,24,2,30,tzinfo=timezone.utc);depois=datetime(2026,12,24,3,30,tzinfo=timezone.utc)
    assert r.reserve(pid,"@c",1,now=antes) is not None and r.count_today(now=antes)==1 and r.count_today(now=depois)==0
    assert r.reserve(pid,"@c",1,now=depois) is not None and r.count_today(now=depois)==1

def test_http_ambiguo_unknown(tmp_path,monkeypatch):
    for resp in [Mock(ok=False,status_code=500,json=lambda:{"foo":1}),Mock(ok=False,status_code=400,json=lambda:[]),Mock(ok=True,json=lambda:{})]:
        pub,r,pid=_pub(tmp_path,monkeypatch)
        with patch("app.publisher.telegram.requests.post",return_value=resp): assert not pub.publish(pid,"oi")[0]
        assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="UNKNOWN"
        r.db.execute("DELETE FROM reservations");r.db.execute("DELETE FROM price_history");r.db.execute("DELETE FROM products");r.db.commit()
def test_timezone_alternativo(tmp_path):
    from datetime import datetime,timezone
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    now=datetime(2026,12,24,1,0,tzinfo=timezone.utc)  # 22h Fortaleza dia 23, 01h UTC dia 24
    assert r.reserve(pid,"@c",1,tz="UTC",now=now) is not None
    assert r.count_today(tz="UTC",now=now)==1 and r.count_today(now=now)==0

def test_http_nao_ok_com_ok_true_unknown(tmp_path,monkeypatch):
    for code in [400,500]:
        pub,r,pid=_pub(tmp_path,monkeypatch)
        with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=False,status_code=code,json=lambda:{"ok":True})):
            assert not pub.publish(pid,"oi")[0]
        assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="UNKNOWN" and r.count_today()==1
        r.db.execute("DELETE FROM reservations");r.db.execute("DELETE FROM price_history");r.db.execute("DELETE FROM products");r.db.commit()
def test_publisher_usa_timezone_config(tmp_path,monkeypatch):
    from app.config import load_config
    monkeypatch.setenv("TIMEZONE","UTC");monkeypatch.setenv("DRY_RUN","false");monkeypatch.setenv("TELEGRAM_BOT_TOKEN","t");monkeypatch.setenv("TELEGRAM_CHANNEL_ID","@c")
    cfg=load_config(str(tmp_path/"x.env"));assert cfg.timezone=="UTC"
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod());pub=Publisher(r,config=cfg)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): assert pub.publish(pid,"oi")[0]
    assert r.count_today(tz="UTC")==1

def test_excecao_inesperada_unknown(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",side_effect=RuntimeError("boom")): assert not pub.publish(pid,"oi")[0]
    assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="UNKNOWN" and r.count_today()==1
def test_spy_timezone(tmp_path,monkeypatch):
    from app.config import load_config
    monkeypatch.setenv("TIMEZONE","UTC");monkeypatch.setenv("DRY_RUN","false");monkeypatch.setenv("TELEGRAM_BOT_TOKEN","t");monkeypatch.setenv("TELEGRAM_CHANNEL_ID","@c")
    cfg=load_config(str(tmp_path/"x.env"));r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    orig=r.reserve;calls=[]
    r.reserve=lambda *a,**k:(calls.append((a,k)),orig(*a,**k))[1]
    pub=Publisher(r,config=cfg)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): pub.publish(pid,"oi")
    assert calls and (calls[0][1].get("tz")=="UTC" or "UTC" in calls[0][0])

def _status(r): return r.db.execute("SELECT status FROM reservations ORDER BY id DESC").fetchone()[0]
def _clean(r):
    r.db.execute("DELETE FROM reservations");r.db.execute("DELETE FROM publications");r.db.execute("DELETE FROM price_history");r.db.execute("DELETE FROM products");r.db.commit()
def test_matriz_http_completa(tmp_path,monkeypatch):
    casos=[(200,{"ok":True},"SENT"),(200,{"ok":False},"FAILED"),(400,{"ok":False},"FAILED"),(500,{"ok":False},"FAILED"),
           (400,{"ok":True},"UNKNOWN"),(500,{"ok":True},"UNKNOWN"),(200,{},"UNKNOWN"),(200,None,"UNKNOWN"),(200,[],"UNKNOWN"),(200,"x","UNKNOWN"),(200,{"ok":"sim"},"UNKNOWN")]
    for code,data,esperado in casos:
        pub,r,pid=_pub(tmp_path,monkeypatch)
        with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=code<400,status_code=code,json=lambda d=data:d)): pub.publish(pid,"oi")
        assert _status(r)==esperado,(code,data)
        _clean(r)
def test_excecoes_variadas_unknown(tmp_path,monkeypatch):
    import requests as rq
    class RespOkRuim:
        @property
        def ok(self): raise RuntimeError("ok")
        def json(self): return {"ok":True}
    efeitos=[RuntimeError("post"),rq.RequestException("gen")]
    for exc in efeitos:
        pub,r,pid=_pub(tmp_path,monkeypatch)
        with patch("app.publisher.telegram.requests.post",side_effect=exc): assert not pub.publish(pid,"oi")[0]
        assert _status(r)=="UNKNOWN" and r.count_today()==1;_clean(r)
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=Mock(side_effect=RuntimeError("json")))): assert not pub.publish(pid,"oi")[0]
    assert _status(r)=="UNKNOWN";_clean(r)
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=RespOkRuim()): assert not pub.publish(pid,"oi")[0]
    assert _status(r)=="UNKNOWN"
def test_retentativa_failed_e_bloqueios(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch)
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":False})): pub.publish(pid,"oi")
    assert _status(r)=="FAILED"
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): assert pub.publish(pid,"oi")[0]
    assert _status(r)=="SENT" and r.db.execute("SELECT COUNT(*) FROM reservations WHERE status IN ('PENDING','SENT','UNKNOWN')").fetchone()[0]==1
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): assert not pub.publish(pid,"oi")[0]

def test_unknown_bloqueia_segunda_sem_http(tmp_path,monkeypatch):
    import requests as rq
    for exc in [rq.Timeout,rq.ConnectionError,rq.RequestException,RuntimeError]:
        pub,r,pid=_pub(tmp_path,monkeypatch);pub.daily_limit=5
        with patch("app.publisher.telegram.requests.post",side_effect=exc) as m:
            assert not pub.publish(pid,"oi")[0];assert m.call_count==1
            assert not pub.publish(pid,"oi")[0];assert m.call_count==1  # sem nova requisição
        assert _status(r)=="UNKNOWN" and r.count_today()==1
        assert r.db.execute("SELECT COUNT(*) FROM reservations WHERE status IN ('PENDING','SENT','UNKNOWN')").fetchone()[0]==1
        _clean(r)
def test_unknown_limite1_bloqueia_outro(tmp_path,monkeypatch):
    import requests as rq
    pub,r,pid=_pub(tmp_path,monkeypatch);pub.daily_limit=1
    pid2=r.add_product(prod(url="https://exemplo.com/z",affiliate_url="https://exemplo.com/az"))
    with patch("app.publisher.telegram.requests.post",side_effect=rq.Timeout): pub.publish(pid,"oi")
    with patch("app.publisher.telegram.requests.post") as m:
        assert not pub.publish(pid2,"oi")[0];assert m.call_count==0
    assert _status(r)=="UNKNOWN"

def _resp_json_ruim():
    return Mock(ok=True,json=Mock(side_effect=RuntimeError("json")))
def _resp_ok_ruim():
    class R:
        @property
        def ok(self): raise RuntimeError("ok")
        def json(self): return {"ok":True}
    return R()
def test_unknown_json_e_ok_bloqueia(tmp_path,monkeypatch):
    for fabrica in [_resp_json_ruim,_resp_ok_ruim]:
        pub,r,pid=_pub(tmp_path,monkeypatch);pub.daily_limit=5
        with patch("app.publisher.telegram.requests.post",return_value=fabrica()) as m:
            assert not pub.publish(pid,"oi")[0]
            assert not pub.publish(pid,"oi")[0];assert m.call_count==1
        assert _status(r)=="UNKNOWN" and r.count_today()==1
        assert r.db.execute("SELECT COUNT(*) FROM reservations WHERE status IN ('PENDING','SENT','UNKNOWN')").fetchone()[0]==1
        _clean(r)
def test_unknown_json_ok_limite1(tmp_path,monkeypatch):
    for i,fabrica in enumerate([_resp_json_ruim,_resp_ok_ruim]):
        sub=tmp_path/str(i);sub.mkdir()
        pub,r,pid=_pub(sub,monkeypatch);pub.daily_limit=1
        pid2=r.add_product(prod(url="https://exemplo.com/w",affiliate_url="https://exemplo.com/aw"))
        assert pid is not None and pid2 is not None and pid!=pid2
        with patch("app.publisher.telegram.requests.post",return_value=fabrica()): pub.publish(pid,"oi")
        assert _status(r)=="UNKNOWN" and r.count_today()==1
        with patch("app.publisher.telegram.requests.post") as m:
            assert not pub.publish(pid2,"oi")[0];assert m.call_count==0
        assert _status(r)=="UNKNOWN"
        assert r.db.execute("SELECT COUNT(*) FROM reservations WHERE status IN ('PENDING','SENT','UNKNOWN')").fetchone()[0]==1

def test_offset_so_apos_sucesso(tmp_path):
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    r=Repo(str(tmp_path/"t.db"));cfg=SimpleNamespace(telegram_token="t",admin_ids=set(),dry_run=True)
    bot=TelegramBot(cfg,r)
    bot.api=lambda *a,**k: (_ for _ in ()).throw(RuntimeError("falha"))
    try: bot.process({"update_id":10,"message":{"text":"/ajuda","chat":{"id":1},"from":{"id":2}}})
    except RuntimeError: pass
    assert bot.offset is None
    bot.api=lambda *a,**k: []
    bot.process({"update_id":10,"message":{"text":"/ajuda","chat":{"id":1},"from":{"id":2}}});assert bot.offset==11
    bot.process({"update_id":11});assert bot.offset==12
def test_publicacao_dia_fuso(tmp_path):
    from datetime import datetime,timezone
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    noite=datetime(2026,12,24,2,30,tzinfo=timezone.utc)  # 23:30 Fortaleza dia 23
    assert r.log_publication(pid,"@c",True,now=noite)
    assert not r.log_publication(pid,"@c",True,now=noite)
    assert r.log_publication(pid,"@c",True,now=datetime(2026,12,24,3,30,tzinfo=timezone.utc))

def test_stop_antes_run(tmp_path):
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    r=Repo(str(tmp_path/"t.db"));bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids=set(),dry_run=True),r)
    bot.stop();bot.stop();bot.run();bot.poll_once();assert not bot.running
def test_migracao_idempotente(tmp_path):
    db=str(tmp_path/"t.db");r=Repo(db);pid=r.add_product(prod());assert r.log_publication(pid,"@c",True)
    r2=Repo(db);assert r2.stats()["publications"]==1
    idx=[x[1] for x in r2.db.execute("PRAGMA index_list(publications)")]
    assert "ux_pub_day" in idx and "ux_pub" not in idx

def test_migracao_converte_fuso(tmp_path):
    import sqlite3
    db=str(tmp_path/"legado.db");c=sqlite3.connect(db)
    c.executescript("CREATE TABLE publications(id INTEGER PRIMARY KEY,product_id INTEGER,channel TEXT,dry_run INTEGER,sent_at TEXT);CREATE UNIQUE INDEX ux_pub ON publications(product_id,channel,date(sent_at));INSERT INTO publications VALUES(1,1,'@c',1,'2026-12-24 02:30:00')")
    c.commit();c.close()
    r=Repo(db)
    assert r.db.execute("SELECT day FROM publications").fetchone()[0]=="2026-12-23"
    idx=[x[1] for x in r.db.execute("PRAGMA index_list(publications)")]
    assert "ux_pub_day" in idx and "ux_pub" not in idx

def test_timestamp_offset_e_invalido(tmp_path):
    import sqlite3,pytest
    for ts,esperado in [("2026-12-24T02:30:00+00:00","2026-12-23")]:
        db=str(tmp_path/"a.db");c=sqlite3.connect(db)
        c.executescript(f"CREATE TABLE publications(id INTEGER PRIMARY KEY,product_id INTEGER,channel TEXT,dry_run INTEGER,sent_at TEXT);INSERT INTO publications VALUES(1,1,'@c',1,'{ts}')");c.commit();c.close()
        assert Repo(db).db.execute("SELECT day FROM publications").fetchone()[0]==esperado
    db=str(tmp_path/"b.db");c=sqlite3.connect(db)
    c.executescript("CREATE TABLE publications(id INTEGER PRIMARY KEY,product_id INTEGER,channel TEXT,dry_run INTEGER,sent_at TEXT);INSERT INTO publications VALUES(1,1,'@c',1,'lixo')");c.commit();c.close()
    with pytest.raises(RuntimeError): Repo(db)

def test_rollback_timestamp_invalido(tmp_path):
    import sqlite3,pytest
    db=str(tmp_path/"legado.db");c=sqlite3.connect(db)
    c.executescript("CREATE TABLE publications(id INTEGER PRIMARY KEY,product_id INTEGER,channel TEXT,dry_run INTEGER,sent_at TEXT);CREATE UNIQUE INDEX ux_pub ON publications(product_id,channel,date(sent_at));INSERT INTO publications VALUES(1,1,'@c',1,'lixo')");c.commit();c.close()
    with pytest.raises(RuntimeError): Repo(db)
    c=sqlite3.connect(db)
    assert "day" not in [r[1] for r in c.execute("PRAGMA table_info(publications)")]
    assert "ux_pub" in [r[1] for r in c.execute("PRAGMA index_list(publications)")]
    assert c.execute("SELECT COUNT(*) FROM publications").fetchone()[0]==1
    c.execute("UPDATE publications SET sent_at='2026-12-24 02:30:00'");c.commit();c.close()
    assert Repo(db).db.execute("SELECT day FROM publications").fetchone()[0]=="2026-12-23"
def test_process_apos_stop(tmp_path):
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    r=Repo(str(tmp_path/"t.db"));bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids={"2"},dry_run=True),r)
    bot.stop()
    assert bot.process({"update_id":5,"message":{"text":"/pausar","chat":{"id":1},"from":{"id":2}}}) is None
    assert not r.paused and bot.offset is None

def test_conflito_indice_rollback_recuperacao(tmp_path):
    import sqlite3,pytest
    db=str(tmp_path/"legado.db");c=sqlite3.connect(db)
    # dois registros dias UTC diferentes, mesmo dia Fortaleza apos conversao
    c.executescript("CREATE TABLE publications(id INTEGER PRIMARY KEY,product_id INTEGER,channel TEXT,dry_run INTEGER,sent_at TEXT);CREATE UNIQUE INDEX ux_pub ON publications(product_id,channel,date(sent_at));INSERT INTO publications VALUES(1,1,'@c',1,'2026-12-23 12:00:00'),(2,1,'@c',1,'2026-12-24 02:30:00')");c.commit();c.close()
    with pytest.raises(sqlite3.IntegrityError): Repo(db)
    c=sqlite3.connect(db)
    assert "day" not in [r[1] for r in c.execute("PRAGMA table_info(publications)")]
    assert "ux_pub" in [r[1] for r in c.execute("PRAGMA index_list(publications)")]
    assert c.execute("SELECT COUNT(*) FROM publications").fetchone()[0]==2
    c.execute("UPDATE publications SET channel='@outro' WHERE id=2");c.commit();c.close()
    r=Repo(db);idx=[x[1] for x in r.db.execute("PRAGMA index_list(publications)")]
    assert "ux_pub_day" in idx and "ux_pub" not in idx and r.stats()["publications"]==2
    assert Repo(db).stats()["publications"]==2
def test_stop_espera_processamento(tmp_path):
    import threading
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    r=Repo(str(tmp_path/"t.db"));bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids={"2"},dry_run=True),r)
    entrou,libera,parou=threading.Event(),threading.Event(),threading.Event()
    def api_lento(*a,**k): entrou.set();libera.wait(5);return []
    bot.api=api_lento
    real=bot._lock;tentou=threading.Event()
    class Wrapper:
        def acquire(self,blocking=True,timeout=-1):
            if threading.current_thread().name=="stop-thread" and not real.acquire(blocking=False):
                tentou.set();return real.acquire()
            return real.acquire(blocking,timeout) if blocking else real.acquire(blocking=False)
        def release(self): real.release()
        def __enter__(self): self.acquire();return self
        def __exit__(self,*a): self.release()
    bot._lock=Wrapper()
    t1=threading.Thread(target=lambda: bot.process({"update_id":1,"message":{"text":"/ajuda","chat":{"id":1},"from":{"id":2}}}));t1.start()
    assert entrou.wait(5)
    t2=threading.Thread(target=lambda:(bot.stop(),parou.set()),name="stop-thread");t2.start()
    assert tentou.wait(5) and not parou.is_set()
    libera.set();t1.join(5);t2.join(5);assert parou.is_set() and not t1.is_alive() and not t2.is_alive()
    assert bot.process({"update_id":2,"message":{"text":"/pausar","chat":{"id":1},"from":{"id":2}}}) is None and not r.paused

def test_run_stop_simultaneos(tmp_path):
    import threading
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    r=Repo(str(tmp_path/"t.db"));bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids=set(),dry_run=True),r)
    chamadas=[];barreira=threading.Barrier(2)
    def api(*a,**k): chamadas.append(a);return []
    bot.api=api
    def rodar(): barreira.wait(5);bot.run()
    def parar(): barreira.wait(5);bot.stop();bot.stop()
    ts=[threading.Thread(target=rodar),threading.Thread(target=parar)]
    [t.start() for t in ts];[t.join(5) for t in ts]
    assert not any(t.is_alive() for t in ts) and not bot.running
    n=len(chamadas);bot.run();assert len(chamadas)==n


def test_stop_primeiro_sem_http(tmp_path):
    import threading
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    chamadas=[]
    class Sessao:
        def post(self,*a,**k): chamadas.append(a);return Mock(ok=True,json=lambda:{"ok":True,"result":[]})
    r=Repo(str(tmp_path/"t.db"))
    bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids=set(),dry_run=True),r,session=Sessao())
    bot.stop();t=threading.Thread(target=bot.run);t.start();t.join(5)
    assert not t.is_alive() and chamadas==[];bot.stop()

def test_stop_tenta_lock_deterministico(tmp_path):
    import threading
    from app.telegram_bot import TelegramBot
    from types import SimpleNamespace
    entrou,libera,tentou,parou=threading.Event(),threading.Event(),threading.Event(),threading.Event();chamadas=[]
    class Sessao:
        def post(self,*a,**k):
            chamadas.append(a);entrou.set();libera.wait(5)
            return Mock(ok=True,json=lambda:{"ok":True,"result":[]})
    r=Repo(str(tmp_path/"t.db"))
    bot=TelegramBot(SimpleNamespace(telegram_token="t",admin_ids=set(),dry_run=True),r,session=Sessao())
    real=bot._lock;nome_stop={}
    class Wrapper:
        def __enter__(self):
            if threading.current_thread().name=="stop-thread":
                if real.acquire(blocking=False):
                    real.release();raise AssertionError("lock deveria estar ocupado")
                tentou.set()
            real.acquire();return self
        def __exit__(self,*a): real.release()
    bot._lock=Wrapper()
    t1=threading.Thread(target=bot.run);t1.start();assert entrou.wait(5)
    t2=threading.Thread(target=lambda:(bot.stop(),parou.set()),name="stop-thread");t2.start()
    assert tentou.wait(5) and not parou.is_set()
    libera.set();t1.join(5);t2.join(5)
    assert parou.is_set() and not bot.running and not t1.is_alive() and not t2.is_alive()
    n=len(chamadas);bot.run();assert len(chamadas)==n

def test_urls_e_timezone_invalidos(tmp_path,monkeypatch):
    from app.engine.validators import validate
    for u in ["javascript:alert(1)","data:text/html,x","http://exemplo.com","https://user:pass@exemplo.com","https://semhost"]:
        assert validate(prod(url=u))
    assert not validate(prod())
    from app.config import load_config
    import pytest
    monkeypatch.setenv("TIMEZONE","Fuso/Invalido")
    with pytest.raises(ValueError): load_config(str(tmp_path/"x.env"))
def test_dry_nao_bloqueia_real(tmp_path,monkeypatch):
    pub,r,pid=_pub(tmp_path,monkeypatch);pub.dry=True
    assert pub.publish(pid,"oi")[0];pub.dry=False
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): assert pub.publish(pid,"oi")[0]
    with patch("app.publisher.telegram.requests.post",return_value=Mock(ok=True,json=lambda:{"ok":True})): assert not pub.publish(pid,"oi")[0]

def test_afiliado_obrigatorio_e_futuro():
    from app.engine.validators import validate
    from datetime import datetime,timezone,timedelta
    assert validate(prod(affiliate_url="")) and validate(prod(affiliate_url="  "))
    assert validate(prod(affiliate_url="https://exemplo.com:99999/x"))
    assert validate(prod(updated_at=datetime.now(timezone.utc)+timedelta(minutes=1)))
    assert validate(prod(name="x"*301))

def test_image_url_e_hostname():
    from app.engine.validators import validate
    assert not validate(prod(image_url=None))
    for u in ["","  ","http://exemplo.com/i.png","https://user@exemplo.com/i","https://exa mplo.com/i","https://exemplo!.com/i"]:
        assert validate(prod(image_url=u)),u
def test_repo_mesma_instancia_threads(tmp_path):
    import threading
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod());erros=[];bar=threading.Barrier(4)
    def trabalho(i):
        try:
            bar.wait(5);r.set_setting(f"k{i}",i);r.get_setting(f"k{i}");r.price_history(pid);r.stats();r.count_today()
        except Exception as e: erros.append(e)
    ts=[threading.Thread(target=trabalho,args=(i,)) for i in range(8)]
    [t.start() for t in ts];[t.join(5) for t in ts]
    assert not erros and not any(t.is_alive() for t in ts)

def test_url_controle_e_rotulo():
    from app.engine.validators import validate
    for u in ["https://exemplo.com/\tx","https://exemplo.com/\nx","https://exemplo.com/\rx","https://"+("a"*64)+".com/x"]:
        assert validate(prod(url=u)),repr(u)
    assert not validate(prod(url="https://"+("a"*63)+".com/x"))
def test_lock_repo_deterministico(tmp_path,monkeypatch):
    import threading
    Real=threading.RLock;tentou=threading.Event()
    class Instrumentado:
        def __init__(self): self._real=Real()
        def acquire(self,blocking=True,timeout=-1):
            if threading.current_thread().name=="op" and not self._real.acquire(blocking=False):
                tentou.set();return self._real.acquire()
            return self._real.acquire(blocking,timeout) if blocking else self._real.acquire(blocking=False)
        def release(self): self._real.release()
        def __enter__(self): self.acquire();return self
        def __exit__(self,*a): self.release()
    monkeypatch.setattr(threading,"RLock",Instrumentado)
    r=Repo(str(tmp_path/"t.db"));monkeypatch.setattr(threading,"RLock",Real)
    terminou=threading.Event();r._lock.acquire()
    t=threading.Thread(target=lambda:(r.stats(),terminou.set()),name="op");t.start()
    assert tentou.wait(5) and not terminou.is_set()
    r._lock.release();t.join(5);assert terminou.is_set() and not t.is_alive()

def test_cursor_protegido_e_controles(tmp_path):
    from app.engine.validators import validate
    r=Repo(str(tmp_path/"t.db"));cur=r.db.execute("SELECT 1")
    assert type(cur).__name__=="_LockedCursor" and cur.fetchone()[0]==1
    for i in list(range(32))+[127]:
        assert validate(prod(url="https://exemplo.com/"+chr(i)+"x")),i
    assert not validate(prod(url="https://"+("a"*63)+".com/x"))
    assert validate(prod(url="https://"+("a"*64)+".com/x"))

def test_cursor_sem_vazamento(tmp_path):
    import pytest
    r=Repo(str(tmp_path/"t.db"));cur=r.db.execute("SELECT 1")
    with pytest.raises(AttributeError): cur.connection
    with pytest.raises(AttributeError): cur._c=1
    assert cur.fetchall()

def test_internos_proxy_bloqueados(tmp_path):
    import pytest
    r=Repo(str(tmp_path/"t.db"));cur=r.db.execute("SELECT 1")
    for obj,attr in [(r.db,"_c"),(r.db,"_l"),(cur,"_c"),(cur,"_l"),(cur,"connection")]:
        with pytest.raises(AttributeError): getattr(obj,attr)
    assert not hasattr(r,"_conn") and cur.fetchone()[0]==1

def test_proxy_sem_dict(tmp_path):
    r=Repo(str(tmp_path/"t.db"));cur=r.db.execute("SELECT 1")
    assert not hasattr(r.db,"__dict__") and not hasattr(cur,"__dict__")
    assert cur.fetchone()[0]==1

def test_dns_limites_totais():
    from app.engine.validators import validate
    h253=".".join(["a"*63,"b"*63,"c"*63,"d"*61]);assert len(h253)==253
    assert not validate(prod(url=f"https://{h253}/x"))
    assert validate(prod(url=f"https://{h253}e/x"))
    assert validate(prod(url="https://-exemplo.com/x")) and validate(prod(url="https://exemplo-.com/x"))

def test_sem_acesso_global_registro(tmp_path):
    import app.database.repository as repo_mod
    assert not hasattr(repo_mod,"_REG") and not hasattr(repo_mod,"_REG_GET") and not hasattr(repo_mod,"_REG_PUT")
    r=Repo(str(tmp_path/"t.db"));assert r.db.execute("SELECT 1").fetchone()[0]==1


def test_proxy_prova_tentativa_lock(tmp_path,monkeypatch):
    import threading
    Real=threading.RLock;tentou=threading.Event()
    class Instrumentado:
        def __init__(self): self._real=Real()
        def acquire(self,blocking=True,timeout=-1):
            if threading.current_thread().name=="op" and not self._real.acquire(blocking=False):
                tentou.set();return self._real.acquire()
            return self._real.acquire(blocking,timeout) if blocking else self._real.acquire(blocking=False)
        def release(self): self._real.release()
        def __enter__(self): self.acquire();return self
        def __exit__(self,*a): self.release()
    monkeypatch.setattr(threading,"RLock",Instrumentado)
    r=Repo(str(tmp_path/"t.db"));monkeypatch.setattr(threading,"RLock",Real)
    terminou=threading.Event();r._lock.acquire()
    t=threading.Thread(target=lambda:(r.db.execute("SELECT 1").fetchone(),terminou.set()),name="op");t.start()
    assert tentou.wait(5) and not terminou.is_set()
    r._lock.release();t.join(5);assert terminou.is_set() and not t.is_alive()

def test_matriz_proxy_lock(tmp_path,monkeypatch):
    import threading
    Real=threading.RLock
    operacoes=[
        lambda r,cur: r.db.execute("SELECT 1"),
        lambda r,cur: r.db.executescript("SELECT 1"),
        lambda r,cur: r.db.isolation_level,
        lambda r,cur: setattr(r.db,"isolation_level",""),
        lambda r,cur: cur.fetchone(),
        lambda r,cur: cur.fetchall(),
        lambda r,cur: cur.fetchmany(1),
        lambda r,cur: list(cur),
        lambda r,cur: cur.description,
        lambda r,cur: r.db.execute("SELECT 1").fetchone(),
    ]
    for i,op in enumerate(operacoes):
        tentou=threading.Event()
        class Instrumentado:
            def __init__(self): self._real=Real()
            def acquire(self,blocking=True,timeout=-1):
                if threading.current_thread().name=="op" and not self._real.acquire(blocking=False):
                    tentou.set();return self._real.acquire()
                return self._real.acquire(blocking,timeout) if blocking else self._real.acquire(blocking=False)
            def release(self): self._real.release()
            def __enter__(self): self.acquire();return self
            def __exit__(self,*a): self.release()
        monkeypatch.setattr(threading,"RLock",Instrumentado)
        r=Repo(str(tmp_path/f"t{i}.db"));monkeypatch.setattr(threading,"RLock",Real)
        cur=r.db.execute("SELECT 1 UNION SELECT 2")
        terminou=threading.Event();r._lock.acquire()
        t=threading.Thread(target=lambda:(op(r,cur),terminou.set()),name="op");t.start()
        assert tentou.wait(5),i
        assert not terminou.is_set(),i
        r._lock.release();t.join(5)
        assert terminou.is_set() and not t.is_alive(),i

def test_recover_stale_startup(tmp_path):
    r=Repo(str(tmp_path/"t.db"));pid=r.add_product(prod())
    rid=r.reserve(pid,"@c",5);assert rid
    assert r.recover_stale(minutes=0)==1
    assert r.db.execute("SELECT status FROM reservations").fetchone()[0]=="UNKNOWN"

def test_limite_por_canal(tmp_path):
    r=Repo(str(tmp_path/"t.db"))
    pids=[r.add_product(prod(name=f"P{i}",affiliate_url=f"https://loja.exemplo.com/{i}")) for i in range(8)]
    assert r.reserve(pids[0],"@a",1)
    assert r.reserve(pids[1],"@a",1) is None
    assert r.reserve(pids[2],"@b",1)
    assert r.count_today()==2
    assert r.count_today(channel="@a")==1
    assert r.count_today(channel="@b")==1
    import threading as th
    res=[];erros=[]
    def w(i):
        try: res.append(r.reserve(pids[3+i],"@c",1))
        except Exception as e: erros.append(e)
    ts=[th.Thread(target=w,args=(i,)) for i in range(5)]
    [t.start() for t in ts];[t.join(10) for t in ts]
    assert not any(t.is_alive() for t in ts)
    assert erros==[]
    assert len(res)==5 and sum(1 for x in res if x)==1

def test_oferta_manual(tmp_path):
    from types import SimpleNamespace
    from app.admin.commands import handle, oferta_step
    r=Repo(str(tmp_path/"t.db"));cfg=SimpleNamespace(admin_ids={"2"},dry_run=True,channel_id="@c",telegram_token=None,daily_limit=5,timezone="America/Fortaleza")
    assert "sem permissão" in handle("/oferta",r,user_id=9,config=cfg)
    assert "Título" in handle("/oferta",r,user_id=2,config=cfg)
    for v in ["Fone X","desc","abc"]:
        out=oferta_step(v,r,user_id=2,config=cfg)
    assert "preço inválido" in out
    for v in ["199,90","299,90","-","eletronicos","-","https://meli.la/abc123"]:
        out=oferta_step(v,r,user_id=2,config=cfg)
    assert "cadastrada" in out and "https://meli.la/abc123" in out and "DRY RUN" in out
    # duplicada
    handle("/oferta",r,user_id=2,config=cfg)
    for v in ["Fone X","-","199,90","-","-","eletronicos","-","https://meli.la/abc123"]:
        out=oferta_step(v,r,user_id=2,config=cfg)
    assert "duplicada" in out
    # cancelamento e link inválido
    handle("/oferta",r,user_id=2,config=cfg)
    assert "cancelado" in oferta_step("/cancelar",r,user_id=2,config=cfg)
    handle("/oferta",r,user_id=2,config=cfg)
    for v in ["Y","-","10,00","-","-","cat","-","http://inseguro.com/x"]:
        out=oferta_step(v,r,user_id=2,config=cfg)
    assert "recusada" in out
