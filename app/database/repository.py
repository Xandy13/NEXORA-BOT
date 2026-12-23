import sqlite3, os, math, threading
from datetime import datetime
from zoneinfo import ZoneInfo
class _LockedCursor:
    def __getattribute__(self,name):
        if name in ("_c","_l"): raise AttributeError("atributo interno protegido")
        return object.__getattribute__(self,name)
    def __init__(self,cur,lock): object.__setattr__(self,"_c",cur);object.__setattr__(self,"_l",lock)
    def __getattr__(self,name):
        if name=="connection": raise AttributeError("conexão original não exposta")
        attr=getattr(object.__getattribute__(self,"_c"),name)
        if callable(attr):
            def wrapped(*a,**k):
                with object.__getattribute__(self,"_l"):
                    r=attr(*a,**k)
                    return _LockedCursor(r,object.__getattribute__(self,"_l")) if hasattr(r,"fetchone") else r
            return wrapped
        with object.__getattribute__(self,"_l"): return attr
    def __setattr__(self,name,value):
        if name in ("_c","_l"): raise AttributeError("atributo interno protegido")
        with object.__getattribute__(self,"_l"): setattr(object.__getattribute__(self,"_c"),name,value)
    def __iter__(self):
        with object.__getattribute__(self,"_l"): return iter(object.__getattribute__(self,"_c").fetchall())
class _LockedConn:
    def __getattribute__(self,name):
        if name in ("_c","_l"): raise AttributeError("atributo interno protegido")
        return object.__getattribute__(self,name)
    def __init__(self,conn,lock): object.__setattr__(self,"_c",conn);object.__setattr__(self,"_l",lock)
    def __getattr__(self,name):
        attr=getattr(object.__getattribute__(self,"_c"),name)
        if callable(attr):
            def wrapped(*a,**k):
                with object.__getattribute__(self,"_l"):
                    r=attr(*a,**k)
                    return _LockedCursor(r,object.__getattribute__(self,"_l")) if hasattr(r,"fetchone") else r
            return wrapped
        return attr
    def __setattr__(self,name,value):
        if name in ("_c","_l"): raise AttributeError("atributo interno protegido")
        with object.__getattribute__(self,"_l"): setattr(object.__getattribute__(self,"_c"),name,value)
    def __enter__(self):
        object.__getattribute__(self,"_l").acquire();object.__getattribute__(self,"_c").__enter__();return self
    def __exit__(self,*a):
        try: return object.__getattribute__(self,"_c").__exit__(*a)
        finally: object.__getattribute__(self,"_l").release()
class Repo:
    def __getattribute__(self,name):
        attr=object.__getattribute__(self,name)
        if callable(attr) and not name.startswith("_") and name not in ("today","db","tz","paused"):
            lock=object.__getattribute__(self,"_lock") if "_lock" in object.__getattribute__(self,"__dict__") else None
            if lock:
                def wrapped(*a,**k):
                    with lock: return attr(*a,**k)
                return wrapped
        return attr
    def __init__(self,path="data/nexora.db",tz="America/Fortaleza"):
        self.tz=tz;self._lock=threading.RLock()
        d=os.path.dirname(os.path.abspath(path));os.makedirs(d,exist_ok=True)
        self._conn=sqlite3.connect(path,timeout=10,check_same_thread=False);self._conn.row_factory=sqlite3.Row;self.db=_LockedConn(self._conn,self._lock);del self._conn
        self.db.execute("PRAGMA foreign_keys=ON");self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,dedup_key TEXT UNIQUE NOT NULL,name TEXT,store TEXT,category TEXT,price REAL,url TEXT,affiliate_url TEXT,data TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS publications(id INTEGER PRIMARY KEY,product_id INTEGER REFERENCES products(id),channel TEXT,dry_run INTEGER,sent_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS price_history(id INTEGER PRIMARY KEY,product_id INTEGER REFERENCES products(id),price REAL,at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,message TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS coupons(id INTEGER PRIMARY KEY,code TEXT,store TEXT,expires TEXT);
        CREATE TABLE IF NOT EXISTS marketplaces(name TEXT PRIMARY KEY,enabled INTEGER);
        CREATE TABLE IF NOT EXISTS offers(id INTEGER PRIMARY KEY,product_id INTEGER UNIQUE REFERENCES products(id),score REAL,valid INTEGER);

        CREATE TABLE IF NOT EXISTS reservations(id INTEGER PRIMARY KEY,product_id INTEGER REFERENCES products(id),channel TEXT,day TEXT,status TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_res_active ON reservations(product_id,channel,day) WHERE status IN ('PENDING','SENT','UNKNOWN');
        """)
        self.db.isolation_level=None
        try:
            self.db.execute("BEGIN IMMEDIATE")
            cols=[r[1] for r in self.db.execute("PRAGMA table_info(publications)")]
            if "day" not in cols: self.db.execute("ALTER TABLE publications ADD COLUMN day TEXT")
            from datetime import timezone as _tz
            for rid,ts in self.db.execute("SELECT id,sent_at FROM publications WHERE day IS NULL").fetchall():
                try:
                    dt=datetime.fromisoformat(ts)
                    if dt.tzinfo is None: dt=dt.replace(tzinfo=_tz.utc)
                    dia=dt.astimezone(ZoneInfo(self.tz)).date().isoformat()
                except Exception as e: raise RuntimeError(f"timestamp histórico inválido na migração: {ts!r}") from e
                self.db.execute("UPDATE publications SET day=? WHERE id=?",(dia,rid))
            self.db.execute("DROP INDEX IF EXISTS ux_pub_day");self.db.execute("CREATE UNIQUE INDEX ux_pub_day ON publications(product_id,channel,day,dry_run)")
            self.db.execute("DROP INDEX IF EXISTS ux_pub")
            self.db.execute("COMMIT")
        except Exception:
            try: self.db.execute("ROLLBACK")
            except Exception: pass
            raise
        finally: self.db.isolation_level=""
    def add_product(self,p):
        try:
            with self.db:
                cur=self.db.execute("INSERT OR IGNORE INTO products(dedup_key,name,store,category,price,url,affiliate_url,data) VALUES(?,?,?,?,?,?,?,?)",(p.dedup_key,p.name,p.store,p.category,p.price,p.url,p.affiliate_url,p.model_dump_json()))
                if cur.rowcount==0: return None
                pid=cur.lastrowid
                self.db.execute("INSERT INTO price_history(product_id,price) VALUES(?,?)",(pid,p.price))
                return pid
        except sqlite3.Error: raise
    def update_price(self,pid,price):
        if not isinstance(price,(int,float)) or math.isnan(price) or math.isinf(price) or price<=0: raise ValueError("preço inválido")
        if not self.db.execute("SELECT 1 FROM products WHERE id=?",(pid,)).fetchone(): raise ValueError("produto inexistente")
        with self.db:
            self.db.execute("UPDATE products SET price=? WHERE id=?",(price,pid))
            self.db.execute("INSERT INTO price_history(product_id,price) VALUES(?,?)",(pid,price))
    def price_history(self,pid):
        return [r["price"] for r in self.db.execute("SELECT price FROM price_history WHERE product_id=? ORDER BY id",(pid,))]
    def upsert_offer(self,pid,score,valid):
        with self.db: self.db.execute("INSERT INTO offers(product_id,score,valid) VALUES(?,?,?) ON CONFLICT(product_id) DO UPDATE SET score=excluded.score,valid=excluded.valid",(pid,score,int(valid)))
    def get_offer(self,pid):
        r=self.db.execute("SELECT * FROM offers WHERE product_id=?",(pid,)).fetchone();return dict(r) if r else None
    def count_today(self,tz='America/Fortaleza',now=None):
        return self.db.execute("SELECT COUNT(*) FROM reservations WHERE day=? AND status IN ('PENDING','SENT','UNKNOWN')",(self.today(tz,now=now),)).fetchone()[0]
    def log_publication(self,pid,channel,dry,tz="America/Fortaleza",now=None):
        try:
            with self.db: self.db.execute("INSERT INTO publications(product_id,channel,dry_run,day) VALUES(?,?,?,?)",(pid,channel,int(dry),self.today(tz,now=now)))
            return True
        except sqlite3.IntegrityError: return False
    def stats(self): return {t:self.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ["products","publications"]}

    def set_setting(self,k,v):
        with self.db: self.db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v)))
    def get_setting(self,k,default=None):
        r=self.db.execute("SELECT value FROM settings WHERE key=?",(k,)).fetchone();return r[0] if r else default
    @property
    def paused(self): return self.get_setting("paused","false")=="true"
    def set_paused(self,v): self.set_setting("paused","true" if v else "false")

    def today(self,tz="America/Fortaleza",now=None): return (now or datetime.now(ZoneInfo(tz))).astimezone(ZoneInfo(tz)).date().isoformat()
    def reserve(self,*a,**k):
        with self._lock: return self._reserve_locked(*a,**k)
    def _reserve_locked(self,pid,channel,limit,tz="America/Fortaleza",now=None):
        day=self.today(tz,now=now);c=self.db
        c.execute("BEGIN IMMEDIATE")
        try:
            n=c.execute("SELECT COUNT(*) FROM reservations WHERE day=? AND status IN ('PENDING','SENT','UNKNOWN')",(day,)).fetchone()[0]
            if n>=limit: c.execute("ROLLBACK");return None
            cur=c.execute("UPDATE reservations SET status='PENDING' WHERE product_id=? AND channel=? AND day=? AND status='FAILED'",(pid,channel,day))
            if cur.rowcount: rid=c.execute("SELECT id FROM reservations WHERE product_id=? AND channel=? AND day=?",(pid,channel,day)).fetchone()[0];c.execute("COMMIT");return rid
            cur=c.execute("INSERT OR IGNORE INTO reservations(product_id,channel,day,status) VALUES(?,?,?,'PENDING')",(pid,channel,day))
            if cur.rowcount==0: c.execute("ROLLBACK");return None
            rid=cur.lastrowid;c.execute("COMMIT");return rid
        except Exception:
            c.execute("ROLLBACK");raise
    def set_reservation(self,rid,status):
        with self.db: self.db.execute("UPDATE reservations SET status=? WHERE id=?",(status,rid))
    def recover_stale(self,minutes=30):
        with self.db:
            cur=self.db.execute("UPDATE reservations SET status='UNKNOWN' WHERE status='PENDING' AND created_at<datetime('now',?)",(f"-{minutes} minutes",))
            return cur.rowcount
