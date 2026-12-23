import os
from dataclasses import dataclass
try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv=lambda *a,**k: False
@dataclass
class Config:
    telegram_token:str|None; channel_id:str|None; admin_ids:set; dry_run:bool; daily_limit:int; database_path:str; interval_minutes:int; timezone:str
def load_config(env_file=".env"):
    load_dotenv(env_file,override=False)
    try: limit=int(os.getenv("DAILY_LIMIT","5")); interval=int(os.getenv("PUBLISH_INTERVAL_MINUTES","60"))
    except ValueError: raise ValueError("DAILY_LIMIT/PUBLISH_INTERVAL_MINUTES inválido")
    if limit<0 or interval<=0: raise ValueError("configuração inválida")
    from zoneinfo import ZoneInfo
    try: ZoneInfo(os.getenv("TIMEZONE","America/Fortaleza"))
    except Exception: raise ValueError("TIMEZONE inválido")
    return Config(os.getenv("TELEGRAM_BOT_TOKEN") or None,os.getenv("TELEGRAM_CHANNEL_ID") or None,
      {x.strip() for x in os.getenv("ADMIN_USER_IDS","").split(",") if x.strip()},
      os.getenv("DRY_RUN","true").lower()!="false",limit,os.getenv("DATABASE_PATH","data/nexora.db"),interval,os.getenv("TIMEZONE","America/Fortaleza"))
