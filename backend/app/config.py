from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=('.env','../.env'), env_prefix='COPILOT_', extra='ignore')
    host: str = '127.0.0.1'
    port: int = 8790
    vision_provider: str = 'mock'
    vision_base_url: str = ''
    vision_api_key: str = ''
    vision_model: str = ''
    comps_provider: str = 'mock'
    sold_comps_url: str = 'https://www.soldcomps.io/v1/sold'
    sold_comps_api_key: str = ''
    ebay_client_id: str = Field('',validation_alias=AliasChoices('COPILOT_EBAY_CLIENT_ID','EBAY_APP_ID'))
    ebay_client_secret: str = Field('',validation_alias=AliasChoices('COPILOT_EBAY_CLIENT_SECRET','EBAY_CERT_ID'))
    tts_provider: str = 'mock'
    tts_base_url: str = ''
    tts_api_key: str = ''
    redis_url: str = ''
    cache_ttl_seconds: int = 172800
    sqlite_path: str = 'buy-pile.sqlite3'
    platform_fee_pct: float = 13.25
    shipping_cost: float = 8.0
    target_profit: float = 20.0
    minimum_sold_samples: int = 3
    fixed_fee: float = 0.40
    target_roi_pct: float = 0.50
    active_gate_enabled: bool = False
    active_to_sold_factor: float = Field(default=0.80, gt=0, le=1)
    api_auth_required: bool = False
    api_access_key: str = ''
    api_scans_per_minute: int = Field(default=10, ge=1, le=120)
    api_scans_per_day: int = Field(default=40, ge=1, le=10000)
    sold_comps_enabled: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
