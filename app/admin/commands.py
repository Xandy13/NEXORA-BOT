import os, json
PUBLIC={"/start","/ajuda"}
def handle(cmd,repo,state=None,user_id=None,config=None):
    admins=config.admin_ids if config else {x.strip() for x in os.getenv("ADMIN_USER_IDS","").split(",") if x.strip()}
    is_admin=str(user_id) in admins
    if cmd in PUBLIC: return "NEXORA OFERTAS — Inteligência em ofertas. Comandos administrativos restritos."
    if not is_admin: return "sem permissão: comando administrativo restrito"
    if cmd in ("/oferta","/cancelar"): return oferta_step(cmd,repo,user_id=user_id,config=config)
    if cmd=="/pausar": repo.set_paused(True);return "publicações pausadas"
    if cmd=="/retomar": repo.set_paused(False);return "publicações retomadas"
    cmds={"/status":f"pausado={repo.paused} dry_run={config.dry_run if config else True}","/estatisticas":str(repo.stats()),"/fontes":"nenhuma fonte habilitada (marketplaces desativados)","/ofertas":f"{repo.stats()['products']} produtos cadastrados"}
    return cmds.get(cmd,"comando desconhecido")


FIELDS=[("name","Título do produto:"),("description","Descrição (ou - para pular):"),("price","Preço atual (ex.: 199,90):"),("previous_price","Preço anterior (ou - para pular):"),("image_url","URL da imagem HTTPS (ou - para pular):"),("category","Categoria:"),("coupon","Cupom (ou - para pular):"),("affiliate_url","Link de afiliado do Mercado Livre:")]
def _flow_key(uid): return f"oferta_flow:{uid}"
def _load(repo,uid):
    raw=repo.get_setting(_flow_key(uid))
    return json.loads(raw) if raw and raw.strip() else None
def _save(repo,uid,state): repo.set_setting(_flow_key(uid),json.dumps(state))
def _clear(repo,uid): repo.set_setting(_flow_key(uid),"")
def _price(v):
    return float(v.strip().replace("R$","").replace(".","").replace(",","."))
def oferta_step(text,repo,user_id=None,config=None):
    admins=config.admin_ids if config else {x.strip() for x in os.getenv("ADMIN_USER_IDS","").split(",") if x.strip()}
    if str(user_id) not in admins: return "sem permissão: comando administrativo restrito"
    state=_load(repo,user_id)
    if text.strip().lower() in ("/cancelar","cancelar"):
        _clear(repo,user_id);return "cadastro cancelado"
    if text.strip()=="/oferta": state=None
    if state is None:
        state={"step":0,"data":{}};_save(repo,user_id,state)
        return "Cadastro de oferta Mercado Livre. Envie /cancelar para sair.\n"+FIELDS[0][1]
    field,_=FIELDS[state["step"]]
    value=text.strip()
    try:
        if field in ("price","previous_price") and value!="-": value=_price(value)
    except Exception:
        return "preço inválido, tente de novo (ex.: 199,90) ou /cancelar"
    if value=="-": value=None
    state["data"][field]=value;state["step"]+=1
    if state["step"]<len(FIELDS):
        _save(repo,user_id,state);return FIELDS[state["step"]][1]
    _clear(repo,user_id)
    from ..models import Product
    from ..engine.validators import validate,score
    from ..intelligence.description_generator import describe
    d=state["data"]
    try:
        prod=Product(name=d["name"] or "",description=d["description"] or "",price=d["price"],previous_price=d["previous_price"],image_url=d["image_url"],store="Mercado Livre",category=d["category"] or "variados",coupon=d["coupon"],url=d["affiliate_url"] or "",affiliate_url=d["affiliate_url"])
    except Exception as e:
        return f"dados inválidos: {e}"
    erros=validate(prod)
    if erros: return "oferta recusada: "+", ".join(erros)
    pid=repo.add_product(prod)
    if pid is None: return "oferta duplicada: já cadastrada"
    repo.upsert_offer(pid,score(prod),True)
    from ..publisher.telegram import Publisher
    pub=Publisher(repo,config=config)
    ok,msg=pub.publish(pid,describe(prod))
    return f"Oferta cadastrada (id {pid}, score {score(prod)}).\n\n{describe(prod)}\n\nPublicação: {msg}"
