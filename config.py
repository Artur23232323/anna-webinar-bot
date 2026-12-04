from typing import Optional
from dotenv import load_dotenv
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    BOT_TOKEN: SecretStr = SecretStr("")
    ADMIN_ID: int = 181009441
    ADMIN_USERNAME: str = "proany"

    DATABASE_URL: str = "sqlite+aiosqlite:///./webinar.db"
    DATA_DIR: Optional[str] = None

    # Реквизиты Оператора ПДн (Анна Маркечко) для документов 152-ФЗ и штампа ПЭП
    OPERATOR_NAME: str = "Маркечко Анна"
    OPERATOR_STATUS: str = ""
    OPERATOR_INN: str = ""
    OPERATOR_OGRNIP: str = ""
    OPERATOR_TELEGRAM: str = "@proany"
    OPERATOR_EMAIL: str = ""

    # Отправлять ли копию подписанного ПЭП согласия также администратору
    SEND_SIGNED_CONSENT_TO_ADMIN: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def admin_mention(self) -> str:
        uname = self.ADMIN_USERNAME.strip().lstrip("@")
        return f"@{uname}" if uname else "@proany"

    def format_operator_title(self) -> str:
        parts = [p.strip() for p in (self.OPERATOR_STATUS, self.OPERATOR_NAME) if p and p.strip()]
        return " ".join(parts) if parts else "Маркечко Анна"

    def format_operator_details(self) -> str:
        details = []
        if self.OPERATOR_OGRNIP.strip():
            details.append(f"ОГРНИП: {self.OPERATOR_OGRNIP.strip()}")
        if self.OPERATOR_INN.strip():
            details.append(f"ИНН: {self.OPERATOR_INN.strip()}")
        if self.OPERATOR_TELEGRAM.strip():
            tg = self.OPERATOR_TELEGRAM.strip()
            if not tg.startswith("@"):
                tg = f"@{tg}"
            details.append(f"Telegram: {tg}")
        if self.OPERATOR_EMAIL.strip():
            details.append(f"Email: {self.OPERATOR_EMAIL.strip()}")
        return ", ".join(details)


settings = Settings()
