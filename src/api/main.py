from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from typing import Dict, List
import json
import os
import asyncio
from datetime import datetime
from contextlib import asynccontextmanager

from ..models.generation_request import GenerationRequest, GenerationResponse, GenerationProgress, TaskStatus
from ..services.generation_service import ImageGenerationService

# WebSocket manager para updates em tempo real
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def send_personal_message(self, message: dict, websocket: WebSocket):
        import json
        await websocket.send_text(json.dumps(message))

    async def broadcast(self, message: dict):
        import json
        for connection in self.active_connections:
            try:
                await connection.send_text(json.dumps(message))
            except:
                # Connection closed, will be removed on disconnect
                pass

# Gerenciador de contexto para startup/shutdown
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    generation_service.start_workers()
    yield
    # Shutdown
    generation_service.stop_workers()

# Inicializar serviços
generation_service = ImageGenerationService(output_dir="output", max_workers=1)
manager = ConnectionManager()

# Criar aplicação FastAPI
app = FastAPI(
    title="AI Image Generation Service",
    description="Serviço profissional de geração de imagens com IA",
    version="1.0.0",
    lifespan=lifespan
)

# Servir arquivos estáticos (imagens geradas)
app.mount("/output", StaticFiles(directory="output"), name="output")

@app.get("/")
async def root():
    """Endpoint raiz com informações da API"""
    return {
        "service": "AI Image Generation Service",
        "version": "1.0.0",
        "status": "running",
        "queue_info": generation_service.get_queue_info()
    }

@app.get("/health")
async def health_check():
    """Endpoint de verificação de saúde da API para monitoramento"""
    queue_info = generation_service.get_queue_info()
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "queue_size": queue_info.get("queue_size", 0)
    }

@app.post("/generate", response_model=GenerationResponse)
async def generate_image(request: GenerationRequest, priority: int = 1):
    """
    Submete uma nova requisição de geração de imagem
    
    - **request**: Parâmetros da geração
    - **priority**: Prioridade na fila (1=alta, 5=baixa)
    """
    try:
        # Callback para WebSocket updates (removido pois agora usamos endpoints específicos)
        def progress_callback(progress: GenerationProgress):
            pass  # Progress será monitorado via /ws/task/{task_id}
        
        # Submeter tarefa
        task_id = generation_service.submit_task(request, priority, progress_callback)
        
        # Retornar response inicial
        return generation_service.get_task_status(task_id)
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/task/{task_id}", response_model=GenerationResponse)
async def get_task_status(task_id: str):
    """
    Obtém o status de uma tarefa específica
    """
    task = generation_service.get_task_status(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")
    return task

@app.delete("/task/{task_id}")
async def cancel_task(task_id: str):
    """
    Cancela uma tarefa (se ainda não iniciou)
    """
    success = generation_service.cancel_task(task_id)
    if not success:
        raise HTTPException(status_code=400, detail="Não foi possível cancelar a tarefa")
    return {"message": "Tarefa cancelada com sucesso"}

@app.get("/tasks", response_model=List[GenerationResponse])
async def list_tasks(status: str = None, limit: int = 50):
    """
    Lista tarefas com filtro opcional por status
    """
    all_tasks = []
    
    # Adicionar tarefas ativas
    all_tasks.extend(generation_service.active_tasks.values())
    
    # Adicionar tarefas completadas
    all_tasks.extend(list(generation_service.completed_tasks.values())[-limit:])
    
    # Filtrar por status se especificado
    if status:
        all_tasks = [task for task in all_tasks if task.status == status]
    
    # Ordenar por data de criação (mais recentes primeiro)
    all_tasks.sort(key=lambda x: x.created_at, reverse=True)
    
    return all_tasks[:limit]

@app.get("/queue/info")
async def get_queue_info():
    """
    Obtém informações sobre a fila de processamento
    """
    return generation_service.get_queue_info()

@app.get("/models")
async def list_models():
    """
    Lista modelos disponíveis e suas informações
    """
    from ..models.generation_request import ModelType
    
    models_info = {}
    for model_type in ModelType:
        try:
            generator = generation_service._get_generator(model_type)
            models_info[model_type.value] = generator.get_model_info()
        except Exception as e:
            models_info[model_type.value] = {"error": str(e)}
    
    return models_info

@app.get("/image/{task_id}/{image_index}")
async def get_image(task_id: str, image_index: int = 1):
    """
    Baixa uma imagem gerada
    """
    task = generation_service.get_task_status(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")
    
    if not task.output_paths or image_index < 1 or image_index > len(task.output_paths):
        raise HTTPException(status_code=404, detail="Imagem não encontrada")
    
    image_path = task.output_paths[image_index - 1]
    if not os.path.exists(image_path):
        raise HTTPException(status_code=404, detail="Arquivo de imagem não encontrado")
    
    return FileResponse(image_path)

@app.websocket("/ws/performance")
async def performance_websocket(websocket: WebSocket):
    """
    WebSocket para métricas de sistema em tempo real
    """
    await websocket.accept()
    try:
        import asyncio
        import psutil
        import json
        
        while True:
            # Coletar métricas de sistema
            memory = psutil.virtual_memory()
            cpu_percent = psutil.cpu_percent(interval=0.1)
            disk = psutil.disk_usage('.')
            
            # Coletar métricas da aplicação
            queue_info = generation_service.get_queue_info()
            
            # Montar payload completo
            performance_data = {
                "timestamp": datetime.now().isoformat(),
                "system": {
                    "cpu_percent": round(cpu_percent, 1),
                    "memory_percent": round(memory.percent, 1),
                    "memory_used_gb": round(memory.used / (1024**3), 2),
                    "memory_total_gb": round(memory.total / (1024**3), 2),
                    "memory_available_gb": round(memory.available / (1024**3), 2),
                    "disk_percent": round(disk.percent, 1),
                    "disk_free_gb": round(disk.free / (1024**3), 2)
                },
                "application": {
                    "queue_size": queue_info["queue_size"],
                    "active_tasks": queue_info["active_tasks"],
                    "completed_tasks": queue_info["completed_tasks"],
                    "workers_running": queue_info["workers_running"],
                    "total_processed": queue_info["stats"]["total_processed"],
                    "total_failed": queue_info["stats"]["total_failed"],
                    "avg_time_per_image": round(queue_info["stats"]["avg_time_per_image"], 2)
                },
                "models": {
                    "loaded_models": len([g for g in generation_service.generators.values() if g.is_loaded])
                }
            }
            
            await websocket.send_text(json.dumps(performance_data))
            await asyncio.sleep(1)  # Update a cada segundo
            
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"Erro no WebSocket de performance: {e}")

@app.websocket("/ws/queue")
async def websocket_queue_endpoint(websocket: WebSocket):
    """WebSocket para monitoramento da fila de tarefas"""
    await manager.connect(websocket)
    try:
        while True:
            queue_info = generation_service.get_queue_info()
            await manager.send_personal_message(queue_info, websocket)
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        manager.disconnect(websocket)

@app.websocket("/ws/task/{task_id}")
async def websocket_task_endpoint(websocket: WebSocket, task_id: str):
    """WebSocket para monitoramento de tarefa específica em tempo real"""
    await websocket.accept()
    
    # Verificação inicial: se a tarefa já está finalizada, enviar status e fechar
    initial_task = generation_service.get_task_status(task_id)
    if not initial_task:
        await websocket.send_text(json.dumps({
            "error": "Task not found",
            "task_id": task_id
        }))
        await websocket.close(code=4004, reason="Task not found")
        return
    
    # Se já está finalizada, enviar status final e fechar
    if initial_task.status.value in ["completed", "failed", "cancelled"]:
        if hasattr(initial_task, 'dict'):
            task_dict = initial_task.dict()
        elif hasattr(initial_task, 'model_dump'):
            task_dict = initial_task.model_dump()
        else:
            task_dict = initial_task.__dict__
            
        # Converter status enum para string se necessário
        if isinstance(task_dict.get('status'), object) and hasattr(task_dict['status'], 'value'):
            task_dict['status'] = task_dict['status'].value
            
        # Converter timestamps para strings ISO
        for dt_field in ['created_at', 'started_at', 'completed_at']:
            if dt_field in task_dict and task_dict[dt_field] and hasattr(task_dict[dt_field], 'isoformat'):
                task_dict[dt_field] = task_dict[dt_field].isoformat()
        
        await websocket.send_text(json.dumps(task_dict))
        await websocket.close(code=1000, reason="Task already completed")
        return
    try:
        while True:
            # Busca informações da tarefa específica (igual ao endpoint REST)
            task_status = generation_service.get_task_status(task_id)
            
            if not task_status:
                await websocket.send_text(json.dumps({
                    "error": "Task not found",
                    "task_id": task_id
                }))
                break
            
            # Usa a mesma serialização que o endpoint REST /task/{task_id}
            # Mas garante que convertemos corretamente para um dicionário primeiro
            if hasattr(task_status, 'dict'):
                task_dict = task_status.dict()
            elif hasattr(task_status, 'model_dump'):
                task_dict = task_status.model_dump()
            else:
                # Fallback para objetos que não têm métodos padrão do Pydantic
                task_dict = task_status.__dict__
                
            # Converter status enum para string se necessário
            if isinstance(task_dict.get('status'), object) and hasattr(task_dict['status'], 'value'):
                task_dict['status'] = task_dict['status'].value
                
            # Converter timestamps para strings ISO
            for dt_field in ['created_at', 'started_at', 'completed_at']:
                if dt_field in task_dict and task_dict[dt_field] and hasattr(task_dict[dt_field], 'isoformat'):
                    task_dict[dt_field] = task_dict[dt_field].isoformat()
                    
            await websocket.send_text(json.dumps(task_dict))
            
            # Para se a tarefa foi concluída, falhou ou cancelada
            if task_status.status.value in ["completed", "failed", "cancelled"]:
                await asyncio.sleep(2)  # Envia status final e depois para
                break
                
            await asyncio.sleep(0.5)  # Atualiza a cada 500ms para tempo real
            
    except WebSocketDisconnect:
        pass
    except Exception as e:
        error_msg = f"WebSocket error: {str(e)}"
        print(error_msg)
        try:
            await websocket.send_text(json.dumps({
                "error": error_msg, 
                "task_id": task_id
            }))
        except Exception:
            pass

@app.get("/performance")
async def get_performance():
    """
    Obtém métricas de performance atuais (snapshot)
    """
    import psutil
    
    memory = psutil.virtual_memory()
    cpu_percent = psutil.cpu_percent(interval=0.1)
    disk = psutil.disk_usage('.')
    
    queue_info = generation_service.get_queue_info()
    
    return {
        "timestamp": generation_service.get_queue_info(),
        "system": {
            "cpu_percent": round(cpu_percent, 1),
            "memory_percent": round(memory.percent, 1),
            "memory_used_gb": round(memory.used / (1024**3), 2),
            "memory_total_gb": round(memory.total / (1024**3), 2),
            "memory_available_gb": round(memory.available / (1024**3), 2),
            "disk_percent": round(disk.percent, 1),
            "disk_free_gb": round(disk.free / (1024**3), 2),
            "load_average": list(psutil.getloadavg()) if hasattr(psutil, 'getloadavg') else None
        },
        "application": queue_info,
        "models": {
            "total_available": len(generation_service.generators),
            "loaded_models": len([g for g in generation_service.generators.values() if g.is_loaded]),
            "model_details": {
                model.value: {
                    "loaded": generator.is_loaded,
                    "device": generator.device
                } for model, generator in generation_service.generators.items()
            }
        }
    }

@app.get("/health")
async def health_check():
    """
    Health check para monitoring
    """
    import psutil
    
    memory = psutil.virtual_memory()
    return {
        "status": "healthy",
        "timestamp": generation_service.get_queue_info(),
        "system": {
            "cpu_percent": psutil.cpu_percent(),
            "memory_percent": memory.percent,
            "memory_available_gb": memory.available / (1024**3),
            "disk_usage": psutil.disk_usage('.').percent
        }
    }

# Handler para erros não tratados
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"detail": f"Erro interno: {str(exc)}"}
    )
