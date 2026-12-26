from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="SA_",
        extra="ignore",   
    )

    ollama_base_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    chat_model: str = "ollama/llama3.2"
    llm_timeout: int = 600
    disable_thinking: bool = True
    vault_dir: Path = Path.home() / "StudyVault"
    ocr_language: str = "eng"      # tesseract code, e.g. "eng" or "eng+mal"
    ollama_num_ctx: int = 8192     # SA_OLLAMA_NUM_CTX: room for several pages of a proof
    openalex_api_key: str = ""     # SA_OPENALEX_API_KEY: optional, raises the search limit
    web_lookup: bool = True        # SA_WEB_LOOKUP=false keeps answers offline
    past_doubt_max_distance: float = 0.5


settings = Settings()