import time, requests, threading
from .admin.commands import handle, oferta_step, _load
class TelegramBot:
    def __init__(self,config,repo,session=requests):
        self.config=config;self.repo=repo;self.session=session;self.offset=int(repo.get_setting("telegram_offset")) if repo.get_setting("telegram_offset") else None;self.running=False;self._stop=threading.Event();self._lock=threading.RLock()
    def api(self,method,**kw):
        with self._lock:
            if self._stop.is_set(): raise RuntimeError("bot encerrado")
            r=self.session.post(f"https://api.telegram.org/bot{self.config.telegram_token}/{method}",json=kw,timeout=10)
            data=r.json()
        if not isinstance(data,dict) or data.get("ok") is not True: raise RuntimeError("Telegram recusou")
        return data.get("result",[])
    def process(self,update):
        with self._lock:
            if self._stop.is_set(): return None
            return self._process_locked(update)
    def _process_locked(self,update):
        msg=update.get("message") or {};text=(msg.get("text") or "").strip()
        reply=None
        uid=(msg.get("from") or {}).get("id")
        if text and not text.startswith("/") and _load(self.repo,uid):
            reply=oferta_step(text,self.repo,user_id=uid,config=self.config)
            chat=(msg.get("chat") or {}).get("id")
            if chat is not None: self.api("sendMessage",chat_id=chat,text=reply)
        elif text.startswith("/"):
            cmd=text.split()[0].split("@")[0]
            reply=handle(cmd,self.repo,user_id=(msg.get("from") or {}).get("id"),config=self.config)
            chat=(msg.get("chat") or {}).get("id")
            if chat is not None: self.api("sendMessage",chat_id=chat,text=reply)
        self.offset=update.get("update_id",-1)+1;self.repo.set_setting("telegram_offset",self.offset)
        return reply
    def poll_once(self):
        if not self.running and self._stop.is_set(): return
        for u in self.api("getUpdates",offset=self.offset,timeout=5):
            if self._stop.is_set(): break
            self.process(u)
    def run(self):
        with self._lock:
            if self._stop.is_set(): return
            self.running=True
        delay=1
        while self.running:
            try: self.poll_once();delay=1
            except Exception: self._stop.wait(delay);delay=min(delay*2,60)
    def stop(self):
        with self._lock: self.running=False;self._stop.set()
