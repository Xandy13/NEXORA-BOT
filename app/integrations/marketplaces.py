from .base import Disabled
# Adaptadores desativados: Mercado Livre/Shopee/AliExpress exigem credenciais e aprovação nos programas oficiais de afiliados/API. Sem scraping.
mercado_livre=Disabled("Mercado Livre"); shopee=Disabled("Shopee"); aliexpress=Disabled("AliExpress")
ALL=[mercado_livre,shopee,aliexpress]
