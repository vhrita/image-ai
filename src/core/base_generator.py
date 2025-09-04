from abc import ABC, abstractmethod
from typing import List, Dict, Any, Callable, Optional
import torch
from PIL import Image

from ..models.generation_request import GenerationRequest, GenerationProgress

class BaseImageGenerator(ABC):
    """Interface abstrata para geradores de imagem"""
    
    def __init__(self, device: str = "auto", cache_dir: str = ".cache"):
        self.device = self._detect_device() if device == "auto" else device
        self.cache_dir = cache_dir
        self.pipeline = None
        self.is_loaded = False
        
    def _detect_device(self) -> str:
        """Detecta o melhor dispositivo disponível"""
        if torch.backends.mps.is_available():
            return "mps"
        elif torch.cuda.is_available():
            return "cuda"
        else:
            return "cpu"
    
    @abstractmethod
    def load_model(self) -> None:
        """Carrega o modelo na memória"""
        pass
    
    @abstractmethod
    def unload_model(self) -> None:
        """Remove o modelo da memória"""
        pass
    
    @abstractmethod
    def generate_image(
        self, 
        request: GenerationRequest,
        progress_callback: Optional[Callable[[GenerationProgress], None]] = None
    ) -> List[Image.Image]:
        """Gera imagens baseado na requisição"""
        pass
    
    @abstractmethod
    def get_model_info(self) -> Dict[str, Any]:
        """Retorna informações sobre o modelo"""
        pass
    
    def apply_post_processing(self, image: Image.Image, request: GenerationRequest) -> Image.Image:
        """Aplica pós-processamento na imagem"""
        from PIL import ImageEnhance, ImageFilter
        
        # Aplicar melhorias se solicitadas
        if request.enhance_sharpness != 1.0:
            enhancer = ImageEnhance.Sharpness(image)
            image = enhancer.enhance(request.enhance_sharpness)
        
        if request.enhance_contrast != 1.0:
            enhancer = ImageEnhance.Contrast(image)
            image = enhancer.enhance(request.enhance_contrast)
        
        if request.enhance_color != 1.0:
            enhancer = ImageEnhance.Color(image)
            image = enhancer.enhance(request.enhance_color)
        
        if request.enhance_brightness != 1.0:
            enhancer = ImageEnhance.Brightness(image)
            image = enhancer.enhance(request.enhance_brightness)
        
        if request.apply_unsharp_mask:
            image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=10, threshold=3))
        
        return image
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """Retorna estatísticas de performance"""
        import psutil
        
        memory = psutil.virtual_memory()
        return {
            "device": self.device,
            "cpu_percent": psutil.cpu_percent(),
            "memory_percent": memory.percent,
            "memory_used_gb": memory.used / (1024**3),
            "memory_total_gb": memory.total / (1024**3),
            "model_loaded": self.is_loaded
        }
