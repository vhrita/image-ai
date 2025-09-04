import torch
from diffusers import StableDiffusionXLPipeline, EulerDiscreteScheduler, EulerAncestralDiscreteScheduler, DPMSolverMultistepScheduler, DDIMScheduler
from typing import List, Dict, Any, Callable, Optional
from PIL import Image
import time
import numpy as np

from ..core.base_generator import BaseImageGenerator
from ..models.generation_request import GenerationRequest, GenerationProgress, TaskStatus, SchedulerType

class StableDiffusionXLGenerator(BaseImageGenerator):
    """Gerador para Stable Diffusion XL"""
    
    def __init__(self, device: str = "auto", cache_dir: str = ".cache"):
        super().__init__(device, cache_dir)
        self.model_id = "stabilityai/stable-diffusion-xl-base-1.0"
        
    def load_model(self) -> None:
        """Carrega o modelo Stable Diffusion XL"""
        if self.is_loaded:
            return
            
        # Usar float32 para MPS, float16 para CUDA
        dtype = torch.float32 if self.device == "mps" else torch.float16
        
        self.pipeline = StableDiffusionXLPipeline.from_pretrained(
            self.model_id,
            torch_dtype=dtype,
            cache_dir=self.cache_dir,
            use_safetensors=True,
            safety_checker=None,
            requires_safety_checker=False
        )
        
        self.pipeline = self.pipeline.to(self.device)
        self.is_loaded = True
        
    def unload_model(self) -> None:
        """Remove o modelo da memória"""
        if self.pipeline:
            del self.pipeline
            self.pipeline = None
        self.is_loaded = False
        torch.cuda.empty_cache() if torch.cuda.is_available() else None
        
    def _configure_scheduler(self, scheduler_type: SchedulerType) -> None:
        """Configura o scheduler baseado no tipo solicitado"""
        if not self.pipeline:
            raise ValueError("Modelo não carregado")
            
        scheduler_mapping = {
            SchedulerType.EULER_DISCRETE: EulerDiscreteScheduler,
            SchedulerType.EULER_ANCESTRAL: EulerAncestralDiscreteScheduler,
            SchedulerType.DPM_MULTISTEP: DPMSolverMultistepScheduler,
            SchedulerType.DDIM: DDIMScheduler
        }
        
        scheduler_class = scheduler_mapping.get(scheduler_type, EulerDiscreteScheduler)
        self.pipeline.scheduler = scheduler_class.from_config(self.pipeline.scheduler.config)
        
    def _apply_optimizations(self, request: GenerationRequest) -> None:
        """Aplica otimizações baseadas na requisição"""
        if request.use_attention_slicing:
            self.pipeline.enable_attention_slicing()
            
        if request.use_cpu_offload and self.device != "cpu":
            self.pipeline.enable_model_cpu_offload()
            
        if request.use_vae_slicing:
            self.pipeline.enable_vae_slicing()
    
    def generate_image(
        self, 
        request: GenerationRequest,
        progress_callback: Optional[Callable[[GenerationProgress], None]] = None
    ) -> List[Image.Image]:
        """Gera imagens usando Stable Diffusion XL"""
        
        if not self.is_loaded:
            self.load_model()
            
        # Configurar scheduler
        self._configure_scheduler(request.scheduler)
        
        # Aplicar otimizações
        self._apply_optimizations(request)
        
        # Preparar gerador com seed se fornecida
        generator = None
        if request.seed is not None:
            generator = torch.manual_seed(request.seed)
            
        # Callback para progresso interno usando nova API
        def step_end_callback(pipe, step_index, timestep, callback_kwargs):
            if progress_callback:
                # step_index começa em 0, então step atual é step_index + 1
                current_step = step_index + 1
                progress = (current_step / request.num_inference_steps) * 100
                progress_update = GenerationProgress(
                    task_id=request.task_id,
                    status=TaskStatus.PROCESSING,
                    progress=progress,
                    current_step=current_step,
                    total_steps=request.num_inference_steps,
                    message=f"Gerando imagem... Passo {current_step}/{request.num_inference_steps}",
                    performance_stats={
                        "device": self.device,
                        "step_time": 0  # Poderia ser calculado
                    }
                )
                try:
                    progress_callback(progress_update)
                except InterruptedError:
                    # Cancelamento detectado - modificar callback_kwargs para forçar parada
                    callback_kwargs["interrupt"] = True
                    raise RuntimeError("Geração cancelada pelo usuário")
            return callback_kwargs
        
        # Gerar imagens usando nova API de callback
        start_time = time.time()
        images = self.pipeline(
            prompt=request.prompt,
            negative_prompt=request.negative_prompt,
            width=request.width,
            height=request.height,
            num_inference_steps=request.num_inference_steps,
            guidance_scale=request.guidance_scale,
            num_images_per_prompt=request.num_images_per_prompt,
            generator=generator,
            callback_on_step_end=step_end_callback,
            callback_on_step_end_tensor_inputs=["latents"]
        ).images
        end_time = time.time()
        
        # Pós-processamento
        if request.enhance_sharpness != 1.0 or request.enhance_contrast != 1.0 or \
           request.enhance_color != 1.0 or request.enhance_brightness != 1.0 or \
           request.apply_unsharp_mask:
            from PIL import ImageEnhance, ImageFilter
            
            for i, img in enumerate(images):
                # Aplicar ajustes
                if request.enhance_sharpness != 1.0:
                    enhancer = ImageEnhance.Sharpness(img)
                    images[i] = enhancer.enhance(request.enhance_sharpness)
                
                if request.enhance_contrast != 1.0:
                    enhancer = ImageEnhance.Contrast(images[i])
                    images[i] = enhancer.enhance(request.enhance_contrast)
                
                if request.enhance_color != 1.0:
                    enhancer = ImageEnhance.Color(images[i])
                    images[i] = enhancer.enhance(request.enhance_color)
                
                if request.enhance_brightness != 1.0:
                    enhancer = ImageEnhance.Brightness(images[i])
                    images[i] = enhancer.enhance(request.enhance_brightness)
                
                if request.apply_unsharp_mask:
                    images[i] = images[i].filter(ImageFilter.UnsharpMask(radius=2, percent=150))
        
        # Cálculo de informações adicionais
        duration = end_time - start_time
        
        return images
        
    def get_model_info(self) -> Dict[str, Any]:
        """Retorna informações sobre o modelo"""
        return {
            "name": "Stable Diffusion XL",
            "version": "1.0",
            "model_id": self.model_id,
            "resolution": "1024x1024",
            "description": "Modelo de difusão de alta qualidade para geração de imagens em resolução superior",
            "parameters": {
                "default_width": 1024,
                "default_height": 1024,
                "recommended_steps": 50,
                "recommended_guidance": 7.5,
                "supports_negative_prompt": True
            },
            "capabilities": {
                "text_to_image": True,
                "image_to_image": False,
                "inpainting": False,
                "upscaling": False
            },
            "performance": {
                "gpu_vram_required": ">=8GB",
                "cpu_memory_required": ">=16GB"
            },
            "device": self.device
        }
        
    def get_image_stats(self, image: Image.Image) -> Dict[str, Any]:
        """Analisa estatísticas da imagem gerada"""
        img_array = np.array(image)
        
        return {
            "width": image.size[0],
            "height": image.size[1],
            "channels": len(img_array.shape),
            "avg_brightness": float(np.mean(img_array)),
            "contrast_std": float(np.std(img_array)),
            "color_channels": {
                "red": float(np.mean(img_array[:,:,0])) if len(img_array.shape) == 3 else None,
                "green": float(np.mean(img_array[:,:,1])) if len(img_array.shape) == 3 else None,
                "blue": float(np.mean(img_array[:,:,2])) if len(img_array.shape) == 3 else None
            }
        }
