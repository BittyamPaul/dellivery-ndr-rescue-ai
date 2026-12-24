import os
from dataclasses import dataclass, field
from cryptography.fernet import Fernet

@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv('DATABASE_URL','sqlite:///./dellivery.db'))
    redis_url: str = field(default_factory=lambda: os.getenv('REDIS_URL',''))
    encryption_key: str = field(default_factory=lambda: os.getenv('DATA_ENCRYPTION_KEY',''))
    fingerprint_key: str = field(default_factory=lambda: os.getenv('FINGERPRINT_KEY',''))
    admin_token: str = field(default_factory=lambda: os.getenv('ADMIN_TOKEN',''))
    tms_url: str = field(default_factory=lambda: os.getenv('TMS_BASE_URL','https://d2fx6o52qv8n2b.cloudfront.net'))
    eval_enabled: bool = field(default_factory=lambda: os.getenv('ENABLE_EVAL_HOOKS','false').lower()=='true')
    rpm: int = 28
    retry_window_seconds: int = field(default_factory=lambda: int(os.getenv('TMS_REPLAY_WINDOW_SECONDS','120')))
    allow_local_limiter: bool = field(default_factory=lambda: os.getenv('ALLOW_LOCAL_LIMITER','false').lower()=='true')
    reminder_minutes: int = 30
    llm_provider:str = field(default_factory=lambda: os.getenv('LLM_PROVIDER','none').lower())
    llm_model:str = field(default_factory=lambda: os.getenv('LLM_MODEL',''))
    openai_key:str = field(default_factory=lambda: os.getenv('OPENAI_API_KEY',''),repr=False)
    gemini_key:str = field(default_factory=lambda: os.getenv('GEMINI_API_KEY','') or os.getenv('GOOGLE_API_KEY',''),repr=False)
    llm_timeout:float = field(default_factory=lambda: float(os.getenv('LLM_TIMEOUT_SECONDS','12')))

    maintenance_token:str = field(default_factory=lambda: os.getenv('MAINTENANCE_TOKEN',''),repr=False)
    maintenance_key:str = field(default_factory=lambda: os.getenv('TMS_API_KEY',''),repr=False)
    voice_enabled:bool = field(default_factory=lambda: os.getenv('VOICE_ENABLED','false').lower()=='true')
    voice_trial_mode:bool = field(default_factory=lambda: os.getenv('VOICE_TRIAL_MODE','false').lower()=='true')
    voice_sid:str = field(default_factory=lambda: os.getenv('TWILIO_ACCOUNT_SID',''),repr=False)
    voice_token:str = field(default_factory=lambda: os.getenv('TWILIO_AUTH_TOKEN',''),repr=False)
    voice_from:str = field(default_factory=lambda: os.getenv('TWILIO_FROM_NUMBER',''),repr=False)
    voice_public_base:str = field(default_factory=lambda: os.getenv('VOICE_PUBLIC_BASE_URL',''))
    voice_allowlist:str = field(default_factory=lambda: os.getenv('VOICE_TEST_ALLOWLIST',''),repr=False)

    def validate(self):
        Fernet(self.encryption_key.encode())
        if len(self.fingerprint_key)<32 or len(self.admin_token)<32:
            raise ValueError('Configure strong FINGERPRINT_KEY and ADMIN_TOKEN')
        if not self.redis_url and not self.allow_local_limiter:
            raise ValueError('Redis required unless explicitly running a single local worker')
        if not 1<=self.rpm<=30: raise ValueError('Invalid TMS rate limit')
        if self.retry_window_seconds<0: raise ValueError('Invalid replay window')
        if self.llm_provider not in ('none','openai','gemini'):raise ValueError('Invalid LLM_PROVIDER')
        if not 1<=self.llm_timeout<=30:raise ValueError('Invalid LLM timeout')
        if self.llm_provider!='none' and (not self.llm_model or not (self.openai_key if self.llm_provider=='openai' else self.gemini_key)):
            raise ValueError('Configured LLM requires model and private API key')


        if self.maintenance_token and (len(self.maintenance_token)<32 or self.maintenance_token==self.admin_token):
            raise ValueError('Maintenance token must be strong and separate from admin token')
        if self.voice_enabled:
            from .voice import validate_voice_config
            validate_voice_config(self)
