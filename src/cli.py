#!/usr/bin/env python3
"""
CLI Interface para o AI Image Generation Service
"""

import click
import requests
import json
import time
import websocket
import threading
import os
from typing import Optional
from dotenv import load_dotenv

# Carregar variáveis de ambiente
load_dotenv()

# Obter porta do servidor da variável de ambiente ou usar 8000 como padrão
API_PORT = os.environ.get("AI_IMAGE_PORT", "8000")
API_BASE_URL = f"http://localhost:{API_PORT}"

@click.group()
def cli():
    """AI Image Generation CLI"""
    pass

@cli.command()
@click.option('--prompt', '-p', required=True, help='Prompt para geração da imagem')
@click.option('--negative-prompt', '-n', help='Negative prompt')
@click.option('--model', '-m', default='stable-diffusion-v1.5', help='Modelo a usar')
@click.option('--width', '-w', default=512, help='Largura da imagem')
@click.option('--height', '-h', default=512, help='Altura da imagem')
@click.option('--steps', '-s', default=20, help='Número de inference steps')
@click.option('--guidance', '-g', default=7.5, help='Guidance scale')
@click.option('--seed', type=int, help='Seed para reproduzibilidade')
@click.option('--priority', default=1, help='Prioridade (1=alta, 5=baixa)')
@click.option('--watch', '-w', is_flag=True, help='Acompanhar progresso em tempo real')
@click.option('--output', '-o', help='Diretório de saída personalizado')
def generate(prompt: str, negative_prompt: Optional[str], model: str, width: int, 
             height: int, steps: int, guidance: float, seed: Optional[int], 
             priority: int, watch: bool, output: Optional[str]):
    """Gera uma nova imagem"""
    
    # Preparar request
    request_data = {
        "prompt": prompt,
        "model": model,
        "width": width,
        "height": height,
        "num_inference_steps": steps,
        "guidance_scale": guidance,
        "priority": priority
    }
    
    if negative_prompt:
        request_data["negative_prompt"] = negative_prompt
    if seed is not None:
        request_data["seed"] = seed
    
    # Submeter geração
    try:
        response = requests.post(f"{API_BASE_URL}/generate", json=request_data)
        response.raise_for_status()
        task_data = response.json()
        task_id = task_data["task_id"]
        
        click.echo(f"✅ Tarefa submetida: {task_id}")
        click.echo(f"🎨 Prompt: {prompt[:50]}...")
        
        if watch:
            _watch_task_progress(task_id)
        else:
            click.echo(f"📡 Use 'ai-image status {task_id}' para acompanhar o progresso")
            
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao submeter tarefa: {e}")

@cli.command()
@click.argument('task_id')
def status(task_id: str):
    """Verifica o status de uma tarefa"""
    
    try:
        response = requests.get(f"{API_BASE_URL}/task/{task_id}")
        response.raise_for_status()
        task = response.json()
        
        # Status colorido
        status_colors = {
            "pending": "yellow",
            "processing": "blue", 
            "completed": "green",
            "failed": "red",
            "cancelled": "magenta"
        }
        
        status_color = status_colors.get(task["status"], "white")
        
        click.echo(f"📋 Task ID: {task_id}")
        click.echo(f"📊 Status: ", nl=False)
        click.secho(task["status"].upper(), fg=status_color)
        click.echo(f"📝 Mensagem: {task['message']}")
        click.echo(f"⏱️  Progresso: {task['progress']:.1f}%")
        
        if task["status"] == "completed" and task.get("output_paths"):
            click.echo(f"🎉 Imagens geradas:")
            for i, path in enumerate(task["output_paths"], 1):
                click.echo(f"   {i}. {path}")
                
            if task.get("generation_time"):
                click.echo(f"⚡ Tempo: {task['generation_time']:.2f}s")
                
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao consultar tarefa: {e}")

@cli.command()
@click.argument('task_id')
def watch(task_id: str):
    """Acompanha o progresso de uma tarefa em tempo real"""
    _watch_task_progress(task_id)

@cli.command()
@click.option('--status-filter', help='Filtrar por status')
@click.option('--limit', default=10, help='Limite de resultados')
def list(status_filter: Optional[str], limit: int):
    """Lista tarefas"""
    
    try:
        params = {"limit": limit}
        if status_filter:
            params["status"] = status_filter
            
        response = requests.get(f"{API_BASE_URL}/tasks", params=params)
        response.raise_for_status()
        tasks = response.json()
        
        if not tasks:
            click.echo("📭 Nenhuma tarefa encontrada")
            return
            
        click.echo(f"📋 {len(tasks)} tarefa(s) encontrada(s):\n")
        
        for task in tasks:
            status_emoji = {
                "pending": "⏳",
                "processing": "🔄", 
                "completed": "✅",
                "failed": "❌",
                "cancelled": "🚫"
            }.get(task["status"], "❓")
            
            click.echo(f"{status_emoji} {task['task_id'][:8]}... - {task['status']} - {task['message'][:50]}...")
            
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao listar tarefas: {e}")

@cli.command()
@click.argument('task_id')
def cancel(task_id: str):
    """Cancela uma tarefa"""
    
    try:
        response = requests.delete(f"{API_BASE_URL}/task/{task_id}")
        response.raise_for_status()
        click.echo(f"✅ Tarefa {task_id} cancelada")
        
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao cancelar tarefa: {e}")

@cli.command()
def queue():
    """Mostra informações da fila"""
    
    try:
        response = requests.get(f"{API_BASE_URL}/queue/info")
        response.raise_for_status()
        info = response.json()
        
        click.echo("📊 Informações da Fila:")
        click.echo(f"   🔄 Na fila: {info['queue_size']}")
        click.echo(f"   ⚡ Processando: {info['active_tasks']}")
        click.echo(f"   ✅ Completadas: {info['completed_tasks']}")
        click.echo(f"   👷 Workers: {info['workers_running']}")
        
        stats = info.get('stats', {})
        if stats.get('total_processed'):
            click.echo(f"\n📈 Estatísticas:")
            click.echo(f"   🎨 Total processadas: {stats['total_processed']}")
            click.echo(f"   ❌ Falhas: {stats['total_failed']}")
            click.echo(f"   ⏱️  Tempo médio: {stats['avg_time_per_image']:.2f}s/imagem")
            
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao consultar fila: {e}")

@cli.command()
def models():
    """Lista modelos disponíveis"""
    
    try:
        response = requests.get(f"{API_BASE_URL}/models")
        response.raise_for_status()
        models_info = response.json()
        
        click.echo("🤖 Modelos Disponíveis:\n")
        
        for model_id, info in models_info.items():
            if "error" in info:
                click.echo(f"❌ {model_id}: {info['error']}")
            else:
                click.echo(f"✅ {model_id}")
                click.echo(f"   📝 Nome: {info.get('model_name', 'N/A')}")
                click.echo(f"   💾 Memória: {info.get('memory_usage_gb', 'N/A')}GB")
                click.echo(f"   📐 Resolução recomendada: {info.get('recommended_resolution', 'N/A')}")
                click.echo(f"   🔧 Carregado: {'✅' if info.get('loaded') else '❌'}")
                click.echo()
                
    except requests.exceptions.RequestException as e:
        click.echo(f"❌ Erro ao consultar modelos: {e}")

def _watch_task_progress(task_id: str):
    """Acompanha progresso via WebSocket"""
    
    progress_data = {"current_step": 0, "total_steps": 0}
    
    def on_message(ws, message):
        try:
            data = json.loads(message)
            progress_data.update(data)
            
            status_emoji = {
                "pending": "⏳",
                "processing": "🔄", 
                "completed": "✅",
                "failed": "❌"
            }.get(data["status"], "❓")
            
            if data["status"] == "processing":
                click.echo(f"\r{status_emoji} {data['progress']:.1f}% - Step {data['current_step']}/{data['total_steps']} - {data['message']}", nl=False)
            else:
                click.echo(f"\n{status_emoji} {data['status'].upper()}: {data['message']}")
                
            if data["status"] in ["completed", "failed", "cancelled"]:
                ws.close()
                
        except json.JSONDecodeError:
            pass
    
    def on_error(ws, error):
        click.echo(f"\n❌ WebSocket error: {error}")
    
    def on_close(ws, close_status_code, close_msg):
        click.echo(f"\n🔌 Conexão fechada")
    
    try:
        ws_url = f"ws://localhost:8000/ws/{task_id}"
        ws = websocket.WebSocketApp(
            ws_url,
            on_message=on_message,
            on_error=on_error, 
            on_close=on_close
        )
        
        click.echo(f"📡 Conectando para acompanhar {task_id}...")
        ws.run_forever()
        
    except Exception as e:
        click.echo(f"❌ Erro na conexão WebSocket: {e}")
        click.echo("💡 Usando polling como fallback...")
        _poll_task_status(task_id)

def _poll_task_status(task_id: str):
    """Fallback: polling para acompanhar progresso"""
    
    while True:
        try:
            response = requests.get(f"{API_BASE_URL}/task/{task_id}")
            response.raise_for_status()
            task = response.json()
            
            status_emoji = {
                "pending": "⏳",
                "processing": "🔄", 
                "completed": "✅",
                "failed": "❌"
            }.get(task["status"], "❓")
            
            click.echo(f"\r{status_emoji} {task['progress']:.1f}% - {task['message']}", nl=False)
            
            if task["status"] in ["completed", "failed", "cancelled"]:
                click.echo(f"\n✅ Finalizado: {task['message']}")
                break
                
            time.sleep(2)
            
        except requests.exceptions.RequestException as e:
            click.echo(f"\n❌ Erro: {e}")
            break
        except KeyboardInterrupt:
            click.echo(f"\n⚠️  Interrompido pelo usuário")
            break

if __name__ == "__main__":
    cli()
