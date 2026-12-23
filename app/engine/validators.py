from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
def _aware(dt):
    if not isinstance(dt,datetime): return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
def validate(p):
    e=[]
    if not p.name or not p.store: e.append("dados incompletos")
    if p.price is None or p.price<=0: e.append("preço inválido")
    if not p.available: e.append("indisponível")
    if p.previous_price is not None and p.previous_price<=p.price: e.append("preço anterior não comprovado como maior")
    for u in [p.url,p.affiliate_url]:
        if not u or urlparse(u).scheme not in ("http","https") or not urlparse(u).netloc: e.append("URL inválida");break
    upd=_aware(p.updated_at)
    if upd is None: e.append("data inválida")
    elif datetime.now(timezone.utc)-upd>timedelta(hours=24): e.append("preço desatualizado (não verificado externamente)")
    if p.coupon:
        exp=_aware(p.coupon_expires) if p.coupon_expires else None
        if p.coupon_expires and exp is None: e.append("data inválida")
        elif exp and exp<datetime.now(timezone.utc): e.append("cupom vencido")
    return e
def score(p):
    if validate(p): return 0
    return min(50+20+(15 if p.image_url else 0)+(15 if p.coupon else 0),100)
