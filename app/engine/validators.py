from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
import math
def _url_ok(u):
    if not isinstance(u,str) or any(ord(c)<=32 or ord(c)==127 for c in u): return False
    try:
        x=urlparse(u);port=x.port
        import re as _re
        return x.scheme=="https" and bool(x.hostname) and bool(_re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+",x.hostname)) and len(x.hostname)<=253 and all(1<=len(r)<=63 for r in x.hostname.split(".")) and not x.username and not x.password and (port is None or 1<=port<=65535) and len(u)<=2048 and " " not in u
    except Exception: return False
def _aware(dt):
    if not isinstance(dt,datetime): return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
def validate(p):
    e=[]
    if not p.name.strip() or not p.store.strip() or len(p.name)>300 or len(p.description)>2000 or len(p.store)>200 or len(p.category)>100 or len(p.coupon or "")>100: e.append("dados incompletos")
    if p.price is None or not math.isfinite(p.price) or p.price<=0: e.append("preço inválido")
    if p.previous_price is not None and (not math.isfinite(p.previous_price) or p.previous_price<=0): e.append("preço anterior inválido")
    if not p.available: e.append("indisponível")
    if p.previous_price is not None and p.previous_price<=p.price: e.append("preço anterior não comprovado como maior")
    for u in [p.url,p.affiliate_url]:
        if not u or not _url_ok(u): e.append("URL inválida");break
    if p.image_url is not None and not _url_ok(p.image_url): e.append("URL inválida")
    if not p.url or not (p.affiliate_url or "").strip(): e.append("URL inválida")
    upd=_aware(p.updated_at)
    if upd is None: e.append("data inválida")
    elif upd>datetime.now(timezone.utc): e.append("data futura inválida")
    elif datetime.now(timezone.utc)-upd>timedelta(hours=24): e.append("preço desatualizado (não verificado externamente)")
    if p.coupon:
        exp=_aware(p.coupon_expires) if p.coupon_expires else None
        if p.coupon_expires and exp is None: e.append("data inválida")
        elif exp and exp<datetime.now(timezone.utc): e.append("cupom vencido")
    return e
def score(p):
    if validate(p): return 0
    return min(50+20+(15 if p.image_url else 0)+(15 if p.coupon else 0),100)
