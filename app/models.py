from pydantic import BaseModel, Field
from datetime import datetime, timezone
class Product(BaseModel):
    name:str; description:str=""; image_url:str|None=None; price:float=Field(gt=0)
    previous_price:float|None=None; currency:str="BRL"; available:bool=True
    store:str; category:str="variados"; coupon:str|None=None; coupon_expires:datetime|None=None
    url:str; affiliate_url:str|None=None; updated_at:datetime=Field(default_factory=lambda:datetime.now(timezone.utc))
    @property
    def dedup_key(self): return f"{self.store.lower()}|{self.url.strip().lower()}"
