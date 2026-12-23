import os, requests
class Publisher:
    def __init__(self,repo,daily_limit=None,config=None):
        self.repo=repo;self.config=config
        self.daily_limit=(config.daily_limit if config else int(os.getenv("DAILY_LIMIT","5"))) if daily_limit is None else daily_limit
        self.token=config.telegram_token if config else os.getenv("TELEGRAM_BOT_TOKEN")
        self.channel=config.channel_id if config else os.getenv("TELEGRAM_CHANNEL_ID")
        self.dry=config.dry_run if config else os.getenv("DRY_RUN","true").lower()!="false"
    def publish(self,pid,text):
        if self.repo.paused: return False,"pausado"
        if self.dry:
            ok=self.repo.log_publication(pid,self.channel or "dry-run",True)
            return (True,"DRY RUN: simulado, nada enviado") if ok else (False,"duplicada")
        if not self.token or not self.channel: return False,"credenciais ausentes: publicação não realizada"
        rid=self.repo.reserve(pid,self.channel,self.daily_limit,getattr(self.config,"timezone","America/Fortaleza") if self.config else "America/Fortaleza")
        if rid is None: return False,"limite diário atingido ou duplicada"
        try:
            r=requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage",json={"chat_id":self.channel,"text":text},timeout=15)
            data=r.json()
        except requests.Timeout: self.repo.set_reservation(rid,"UNKNOWN");return False,"timeout (resultado incerto)"
        except requests.RequestException: self.repo.set_reservation(rid,"UNKNOWN");return False,"falha de transporte (resultado incerto)"
        except ValueError: self.repo.set_reservation(rid,"UNKNOWN");return False,"JSON inválido"
        if not isinstance(data,dict) or "ok" not in data: self.repo.set_reservation(rid,"UNKNOWN");return False,"resposta ambígua do Telegram (resultado incerto)"
        if data.get("ok") is False: self.repo.set_reservation(rid,"FAILED");return False,f"Telegram recusou: {data.get('description','rejeição confirmada')}"
        if data.get("ok") is not True or not r.ok: self.repo.set_reservation(rid,"UNKNOWN");return False,"resposta ambígua do Telegram (resultado incerto)"
        self.repo.set_reservation(rid,"SENT");self.repo.log_publication(pid,self.channel,False)
        return True,"publicado e confirmado pela API"
