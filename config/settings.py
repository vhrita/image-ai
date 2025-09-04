import os
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    """Configurações da aplicação"""
    
    # API
    app_name: str = "AI Image Generation Service"
    app_version: str = "1.0.0"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    
    # Diretórios
    output_dir: str = "output"
    cache_dir: str = ".cache"
    logs_dir: str = "logs"
    
    # Performance
    max_workers: int = 1
    max_queue_size: int = 100
    task_timeout_seconds: int = 300  # 5 minutos
    
    # Modelos
    default_model: str = "stable-diffusion-v1.5"
    models_cache_dir: str = ".cache"
    
    # Limites
    max_image_size: int = 1024
    max_inference_steps: int = 100
    max_images_per_request: int = 4
    
    # Segurança
    enable_safety_checker: bool = False
    api_key: Optional[str] = None
    cors_origins: str = "*"
    
    # Hardware acceleration
    use_mps: bool = False
    use_cuda: bool = False
    
    # Logging
    log_level: str = "INFO"
    log_format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    log_file: str = "logs/server.log"
    
    # Monitoring
    enable_metrics: bool = False
    metrics_port: int = 8001
    
    class Config:
        env_file = ".env"
        env_prefix = "AI_IMAGE_"

settings = Settings()
