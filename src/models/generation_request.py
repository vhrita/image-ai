from pydantic import BaseModel, Field
from typing import Optional, List, Literal
from enum import Enum
import uuid
from datetime import datetime

class ModelType(str, Enum):
    """Modelos disponíveis"""
    STABLE_DIFFUSION_V15 = "stable-diffusion-v1.5"
    STABLE_DIFFUSION_XL = "stable-diffusion-xl"
    QWEN_IMAGE = "qwen-image"

class SchedulerType(str, Enum):
    """Schedulers disponíveis"""
    EULER_DISCRETE = "euler_discrete"
    EULER_ANCESTRAL = "euler_ancestral"
    DPM_MULTISTEP = "dpm_multistep"
    DDIM = "ddim"

class TaskStatus(str, Enum):
    """Status das tasks"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class GenerationRequest(BaseModel):
    """Request para geração de imagem"""
    
    # Identificação
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    
    # Modelo e configurações básicas
    model: ModelType = Field(default=ModelType.STABLE_DIFFUSION_V15)
    scheduler: SchedulerType = Field(default=SchedulerType.EULER_DISCRETE)
    
    # Prompts
    prompt: str = Field(..., min_length=1, max_length=2000)
    negative_prompt: Optional[str] = Field(default="", max_length=1000)
    
    # Configurações de geração
    width: int = Field(default=512, ge=64, le=2048)
    height: int = Field(default=512, ge=64, le=2048)
    num_inference_steps: int = Field(default=20, ge=1, le=100)
    guidance_scale: float = Field(default=7.5, ge=1.0, le=20.0)
    num_images_per_prompt: int = Field(default=1, ge=1, le=4)
    
    # Seed e determinismo
    seed: Optional[int] = Field(default=None, ge=0, le=2**32-1)
    eta: float = Field(default=0.0, ge=0.0, le=1.0)
    
    # Pós-processamento
    enhance_sharpness: float = Field(default=1.0, ge=0.5, le=2.0)
    enhance_contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    enhance_color: float = Field(default=1.0, ge=0.5, le=2.0)
    enhance_brightness: float = Field(default=1.0, ge=0.5, le=2.0)
    apply_unsharp_mask: bool = Field(default=False)
    
    # Configurações de performance
    use_attention_slicing: bool = Field(default=True)
    use_cpu_offload: bool = Field(default=False)
    use_vae_slicing: bool = Field(default=True)
    
    # Metadados
    user_id: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.now)

class GenerationResponse(BaseModel):
    """Response da geração"""
    task_id: str
    status: TaskStatus
    message: str
    progress: float = Field(default=0.0, ge=0.0, le=100.0)
    
    # Informações de progresso
    current_step: Optional[int] = None
    total_steps: Optional[int] = None
    
    # Resultados
    output_paths: List[str] = Field(default_factory=list)
    generation_time: Optional[float] = None
    model_used: Optional[ModelType] = None
    
    # Metadados técnicos
    image_stats: Optional[dict] = None
    performance_stats: Optional[dict] = None
    
    # Timestamps
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)

class GenerationProgress(BaseModel):
    """Progress update para WebSocket"""
    task_id: str
    status: TaskStatus
    progress: float
    current_step: int
    total_steps: int
    message: str
    performance_stats: Optional[dict] = None
    timestamp: datetime = Field(default_factory=datetime.now)
