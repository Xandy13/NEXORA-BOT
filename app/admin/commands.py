import os
PUBLIC={"/start","/ajuda"}
def handle(cmd,repo,state=None,user_id=None,config=None):
    admins=config.admin_ids if config else {x.strip() for x in os.getenv("ADMIN_USER_IDS","").split(",") if x.strip()}
    is_admin=str(user_id) in admins
    if cmd in PUBLIC: return "NEXORA OFERTAS — Inteligência em ofertas. Comandos administrativos restritos."
    if not is_admin: return "sem permissão: comando administrativo restrito"
    if cmd=="/pausar": repo.set_paused(True);return "publicações pausadas"
    if cmd=="/retomar": repo.set_paused(False);return "publicações retomadas"
    cmds={"/status":f"pausado={repo.paused} dry_run={config.dry_run if config else True}","/estatisticas":str(repo.stats()),"/fontes":"nenhuma fonte habilitada (marketplaces desativados)","/ofertas":f"{repo.stats()['products']} produtos cadastrados"}
    return cmds.get(cmd,"comando desconhecido")
