import logging
from apscheduler.schedulers.background import BackgroundScheduler
log=logging.getLogger("nexora")
def make_scheduler(config,repo,cycle=None):
    sched=BackgroundScheduler(timezone=config.timezone)
    def job():
        if repo.paused: log.info("ciclo ignorado: pausado");return
        log.info("nenhuma fonte habilitada; nada a buscar")
        if cycle: cycle()
    sched.add_job(job,"interval",minutes=config.interval_minutes,id="publish_cycle",replace_existing=True)
    return sched
