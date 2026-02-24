"""
Configuration management using Pydantic Settings.
Loads configuration from environment variables and .env file.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # MQTT Configuration
    mqtt_host: str = "localhost"
    mqtt_port: int = 8883
    mqtt_user: str = ""
    mqtt_password: str = ""
    mqtt_client_id: str = "birdiary_webapp"
    
    # MQTT Topics
    topic_image: str = "birdiary/image"
    topic_classification: str = "birdiary/classification"
    
    # Database
    database_url: str = "sqlite+aiosqlite:///./data/birdiary.db"
    
    # Storage paths
    gif_storage_path: str = "./data/gifs"
    image_storage_path: str = "./data/images"
    
    # Box ID (for multi-box support)
    default_box_id: str = "box_01"
    
    # GIF Settings
    gif_frame_duration_ms: int = 200  # 5 fps
    
    @property
    def gif_path(self) -> Path:
        """Get GIF storage path as Path object."""
        return Path(self.gif_storage_path)
    
    @property
    def image_path(self) -> Path:
        """Get image storage path as Path object."""
        return Path(self.image_storage_path)


# Global settings instance
settings = Settings()
