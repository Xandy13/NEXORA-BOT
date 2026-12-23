def describe(p):
    lines=["🔥 OFERTA ENCONTRADA","",p.name]
    if p.description: lines+=["",p.description]
    if p.previous_price and p.previous_price>p.price: lines+=["",f"De: R$ {p.previous_price:.2f}".replace(".",",")]
    lines+=["",f"💰 Preço: R$ {p.price:.2f}".replace(".",",")]
    if p.coupon: lines.append(f"🎟️ Cupom: {p.coupon}")
    lines+=[f"🛒 Loja: {p.store}","",f"🔗 COMPRAR: {p.affiliate_url}","","🟣 NEXORA OFERTAS","Inteligência em ofertas.","Link de afiliado."]
    return "\n".join(lines)
