import asyncio
import threading
import uuid
from typing import Dict, Optional, Callable, Any
from datetime import datetime
from queue import Queue, PriorityQueue
import time
import os
from dataclasses import dataclass, field

from ..models.generation_request import GenerationRequest, GenerationResponse, GenerationProgress, TaskStatus, ModelType
from ..models.stable_diffusion_v15 import StableDiffusionV15Generator
from ..models.stable_diffusion_xl import StableDiffusionXLGenerator
from ..core.base_generator import BaseImageGenerator

@dataclass
class TaskItem:
    """Item da fila de tarefas"""
    priority: int
    created_at: float = field(default_factory=time.time)
    request: GenerationRequest = None
    
    def __lt__(self, other):
        return self.priority < other.priority

class ImageGenerationService:
    """Serviço de geração de imagens com fila de tarefas"""
    
    def __init__(self, output_dir: str = "output", max_workers: int = 1):
        self.output_dir = output_dir
        self.max_workers = max_workers
        
        # Fila de tarefas e resultados
        self.task_queue = PriorityQueue()
        self.active_tasks: Dict[str, GenerationResponse] = {}
        self.completed_tasks: Dict[str, GenerationResponse] = {}
        
        # Tarefas canceladas e em processamento
        self.cancelled_tasks: set = set()
        self.processing_tasks: Dict[str, threading.Thread] = {}
        self.stop_flags: Dict[str, threading.Event] = {}  # Flags para forçar parada
        
        # Generators para cada modelo
        self.generators: Dict[ModelType, BaseImageGenerator] = {}
        
        # Callbacks para progress
        self.progress_callbacks: Dict[str, Callable[[GenerationProgress], None]] = {}
        
        # Worker threads
        self.workers = []
        self.is_running = False
        
        # Estatísticas
        self.stats = {
            "total_processed": 0,
            "total_failed": 0,
            "total_time": 0.0,
            "avg_time_per_image": 0.0
        }
        
        os.makedirs(output_dir, exist_ok=True)
        
    def _get_generator(self, model_type: ModelType) -> BaseImageGenerator:
        """Obtém ou cria gerador para o modelo especificado"""
        if model_type not in self.generators:
            if model_type == ModelType.STABLE_DIFFUSION_V15:
                self.generators[model_type] = StableDiffusionV15Generator(cache_dir=".cache")
            elif model_type == ModelType.STABLE_DIFFUSION_XL:
                self.generators[model_type] = StableDiffusionXLGenerator(cache_dir=".cache")
            elif model_type == ModelType.QWEN_IMAGE:
                # Futura implementação - por enquanto retorna um erro
                raise ValueError(f"Modelo {model_type} ainda não implementado")
            else:
                raise ValueError(f"Modelo {model_type} não suportado")
                
        return self.generators[model_type]
    
    def submit_task(
        self, 
        request: GenerationRequest, 
        priority: int = 1,
        progress_callback: Optional[Callable[[GenerationProgress], None]] = None
    ) -> str:
        """Submete uma nova tarefa para a fila"""
        
        # Criar response inicial
        response = GenerationResponse(
            task_id=request.task_id,
            status=TaskStatus.PENDING,
            message="Tarefa adicionada à fila",
            model_used=request.model,
            created_at=request.created_at,
            current_step=0,
            total_steps=request.num_inference_steps
        )
        
        # Armazenar tarefa
        self.active_tasks[request.task_id] = response
        
        # Armazenar callback se fornecido
        if progress_callback:
            self.progress_callbacks[request.task_id] = progress_callback
        
        # Adicionar à fila
        task_item = TaskItem(priority=priority, request=request)
        self.task_queue.put(task_item)
        
        return request.task_id
    
    def get_task_status(self, task_id: str) -> Optional[GenerationResponse]:
        """Obtém o status de uma tarefa"""
        if task_id in self.active_tasks:
            return self.active_tasks[task_id]
        elif task_id in self.completed_tasks:
            return self.completed_tasks[task_id]
        return None
    
    def cancel_task(self, task_id: str) -> bool:
        """Cancela uma tarefa em qualquer estado"""
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            
            # Marcar como cancelada
            self.cancelled_tasks.add(task_id)
            
            if task.status == TaskStatus.PENDING:
                # Tarefa ainda não iniciou, cancelar diretamente
                task.status = TaskStatus.CANCELLED
                task.message = "Tarefa cancelada pelo usuário"
                task.completed_at = datetime.now()
                self._move_to_completed(task_id)
                return True
                
            elif task.status == TaskStatus.PROCESSING:
                # Tarefa em processamento, marcar para cancelamento
                task.status = TaskStatus.CANCELLED
                task.message = "Cancelamento solicitado - finalizando processamento atual..."
                
                # Atualizar callback de progresso se existir
                if task_id in self.progress_callbacks:
                    try:
                        progress_update = GenerationProgress(
                            task_id=task_id,
                            status=TaskStatus.CANCELLED,
                            progress=task.progress,
                            current_step=0,
                            total_steps=0,
                            message="Tarefa cancelada pelo usuário"
                        )
                        self.progress_callbacks[task_id](progress_update)
                    except Exception:
                        pass  # Ignorar erros no callback
                        
                return True
                
        # Verificar se já foi cancelada ou completada
        elif task_id in self.completed_tasks:
            task = self.completed_tasks[task_id]
            if task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]:
                return False  # Já finalizada, não pode cancelar
                
        return False
    
    def start_workers(self) -> None:
        """Inicia os workers para processamento"""
        if self.is_running:
            return
            
        self.is_running = True
        
        for i in range(self.max_workers):
            worker = threading.Thread(target=self._worker_loop, name=f"ImageWorker-{i}")
            worker.daemon = True
            worker.start()
            self.workers.append(worker)
    
    def stop_workers(self) -> None:
        """Para os workers"""
        self.is_running = False
        
        # Aguardar workers terminarem
        for worker in self.workers:
            if worker.is_alive():
                worker.join(timeout=5.0)
        
        self.workers.clear()
    
    def _worker_loop(self) -> None:
        """Loop principal do worker"""
        import queue
        
        while self.is_running:
            try:
                # Pegar próxima tarefa (timeout para permitir shutdown)
                task_item = self.task_queue.get(timeout=1.0)
                self._process_task(task_item.request)
                self.task_queue.task_done()
                
            except queue.Empty:
                # Fila vazia, continuar aguardando
                continue
            except Exception as e:
                if self.is_running:  # Só logar se não estivermos parando
                    print(f"Erro no worker: {e}")
                continue
    
    def _process_task(self, request: GenerationRequest) -> None:
        """Processa uma tarefa de geração"""
        task_id = request.task_id
        
        try:
            # Verificar se foi cancelada antes de iniciar
            if task_id in self.cancelled_tasks:
                self._update_task_status(
                    task_id,
                    TaskStatus.CANCELLED,
                    "Tarefa cancelada antes do processamento",
                    completed_at=datetime.now()
                )
                self._move_to_completed(task_id)
                return
            
            # Atualizar status
            self._update_task_status(
                task_id, 
                TaskStatus.PROCESSING, 
                "Iniciando geração...",
                started_at=datetime.now()
            )
            
            # Registrar que a tarefa está sendo processada
            self.processing_tasks[task_id] = threading.current_thread()
            
            # Obter gerador
            generator = self._get_generator(request.model)
            
            # Callback para progress com verificação de cancelamento
            def progress_callback(progress: GenerationProgress):
                # Verificar se foi cancelada durante o processamento
                if task_id in self.cancelled_tasks:
                    progress.status = TaskStatus.CANCELLED
                    progress.message = "Processamento cancelado"
                
                # Atualizar progresso
                self._update_task_progress(task_id, progress)
                    
                # Se cancelada, interromper o processamento levantando exceção
                if task_id in self.cancelled_tasks:
                    raise InterruptedError("Tarefa cancelada durante processamento")
            
            # Gerar imagens
            start_time = time.time()
            images = generator.generate_image(request, progress_callback)
            generation_time = time.time() - start_time
            
            # Verificar novamente se foi cancelada após a geração
            if task_id in self.cancelled_tasks:
                self._update_task_status(
                    task_id,
                    TaskStatus.CANCELLED,
                    "Tarefa cancelada após geração",
                    completed_at=datetime.now()
                )
                self._move_to_completed(task_id)
                return
            
            # Salvar imagens
            output_paths = []
            for i, image in enumerate(images):
                filename = f"{task_id}_{i+1}.png"
                output_path = os.path.join(self.output_dir, filename)
                image.save(output_path, "PNG", optimize=True)
                output_paths.append(output_path)
            
            # Obter estatísticas da primeira imagem
            image_stats = generator.get_image_stats(images[0]) if images else None
            performance_stats = generator.get_performance_stats()
            
            # Atualizar estatísticas globais
            self._update_stats(generation_time, len(images))
            
            # Completar tarefa
            self._complete_task(
                task_id,
                output_paths,
                generation_time,
                image_stats,
                performance_stats
            )
            
        except InterruptedError:
            # Tarefa foi cancelada durante processamento
            self._update_task_status(
                task_id,
                TaskStatus.CANCELLED,
                "Tarefa cancelada durante processamento",
                completed_at=datetime.now()
            )
            self._move_to_completed(task_id)
            
        except Exception as e:
            self._fail_task(task_id, str(e))
            
        finally:
            # Limpeza: remover da lista de processamento
            if task_id in self.processing_tasks:
                del self.processing_tasks[task_id]
            if task_id in self.cancelled_tasks:
                self.cancelled_tasks.remove(task_id)
    
    def _update_task_status(
        self, 
        task_id: str, 
        status: TaskStatus, 
        message: str,
        **kwargs
    ) -> None:
        """Atualiza o status de uma tarefa"""
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            task.status = status
            task.message = message
            
            # Atualizar campos adicionais
            for key, value in kwargs.items():
                if hasattr(task, key):
                    setattr(task, key, value)
    
    def _update_task_progress(self, task_id: str, progress: GenerationProgress) -> None:
        """Atualiza o progresso de uma tarefa"""
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            task.progress = progress.progress
            task.status = progress.status
            task.message = progress.message
            task.current_step = progress.current_step
            task.total_steps = progress.total_steps
            
            # Chamar callback se registrado
            if task_id in self.progress_callbacks:
                self.progress_callbacks[task_id](progress)
    
    def _complete_task(
        self, 
        task_id: str, 
        output_paths: list, 
        generation_time: float,
        image_stats: dict,
        performance_stats: dict
    ) -> None:
        """Completa uma tarefa com sucesso"""
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            task.status = TaskStatus.COMPLETED
            task.message = f"Geração concluída - {len(output_paths)} imagem(ns)"
            task.progress = 100.0
            task.output_paths = output_paths
            task.generation_time = generation_time
            task.image_stats = image_stats
            task.performance_stats = performance_stats
            task.completed_at = datetime.now()
            
            self._move_to_completed(task_id)
    
    def _fail_task(self, task_id: str, error_message: str) -> None:
        """Marca uma tarefa como falha"""
        if task_id in self.active_tasks:
            task = self.active_tasks[task_id]
            task.status = TaskStatus.FAILED
            task.message = f"Erro: {error_message}"
            task.completed_at = datetime.now()
            
            self._move_to_completed(task_id)
            self.stats["total_failed"] += 1
    
    def _move_to_completed(self, task_id: str) -> None:
        """Move tarefa para lista de completadas"""
        if task_id in self.active_tasks:
            self.completed_tasks[task_id] = self.active_tasks.pop(task_id)
            
            # Remover callback
            if task_id in self.progress_callbacks:
                del self.progress_callbacks[task_id]
    
    def _update_stats(self, generation_time: float, num_images: int) -> None:
        """Atualiza estatísticas globais"""
        self.stats["total_processed"] += num_images
        self.stats["total_time"] += generation_time
        
        if self.stats["total_processed"] > 0:
            self.stats["avg_time_per_image"] = self.stats["total_time"] / self.stats["total_processed"]
    
    def get_queue_info(self) -> Dict[str, Any]:
        """Retorna informações sobre a fila"""
        return {
            "queue_size": self.task_queue.qsize(),
            "active_tasks": len(self.active_tasks),
            "completed_tasks": len(self.completed_tasks),
            "workers_running": len([w for w in self.workers if w.is_alive()]),
            "stats": self.stats.copy()
        }
