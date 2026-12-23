import signal, threading
from .config import load_config
from .database.repository import Repo
from .scheduler.jobs import make_scheduler
from .telegram_bot import TelegramBot
def main():
    cfg=load_config();repo=Repo(cfg.database_path,tz=cfg.timezone);repo.recover_stale(minutes=0)
    print("NEXORA BOT iniciado",repo.stats(),"dry_run=",cfg.dry_run,"limite=",cfg.daily_limit,"pausado=",repo.paused,flush=True)
    sched=make_scheduler(cfg,repo);sched.start()
    bot=TelegramBot(cfg,repo) if cfg.telegram_token else None
    stop=threading.Event()
    def shutdown(*_):
        if bot: bot.stop()
        sched.shutdown(wait=False);stop.set()
    signal.signal(signal.SIGINT,shutdown);signal.signal(signal.SIGTERM,shutdown)
    try:
        if bot: bot.run()
        else:
            print("sem token do Telegram: processo ativo aguardando configuração",flush=True);stop.wait()
    finally:
        if sched.running: sched.shutdown(wait=False)
if __name__=="__main__": main()
