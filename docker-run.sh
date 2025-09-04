#!/bin/bash
# docker-run.sh - Script para executar o AI Image Generation Service em container
# Created: September 3, 2025

set -e  # Abort script at first error

# Cores para output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}=== AI Image Generation Service - Execução via Docker ===${NC}"

# Verificar se o Docker está instalado
if ! command -v docker &> /dev/null; then
    echo -e "${RED}Docker não encontrado. Por favor, instale o Docker.${NC}"
    exit 1
fi

# Verificar se o docker-compose está instalado
if ! command -v docker compose &> /dev/null; then
    echo -e "${YELLOW}Docker Compose não encontrado. Tentando usar 'docker-compose'...${NC}"
    if ! command -v docker-compose &> /dev/null; then
        echo -e "${RED}Docker Compose não encontrado. Por favor, instale o Docker Compose.${NC}"
        exit 1
    fi
    COMPOSE_CMD="docker-compose"
else
    COMPOSE_CMD="docker compose"
fi

# Verificar se existe arquivo .env
if [ ! -f .env ]; then
    echo -e "${YELLOW}Arquivo .env não encontrado. Criando a partir do modelo...${NC}"
    cp .env.example .env
    echo -e "${YELLOW}ATENÇÃO: Configure seu arquivo .env conforme necessário${NC}"
fi

# Criar diretórios necessários
mkdir -p output logs

# Ações baseadas nos argumentos
case "$1" in
    build)
        echo -e "${BLUE}Construindo a imagem Docker...${NC}"
        $COMPOSE_CMD build
        ;;
    up)
        echo -e "${BLUE}Iniciando contêiner em modo detached...${NC}"
        $COMPOSE_CMD up -d
        echo -e "${GREEN}✓ Serviço iniciado em http://localhost:8000${NC}"
        echo -e "${YELLOW}Para ver os logs, execute: ./docker-run.sh logs${NC}"
        ;;
    down)
        echo -e "${BLUE}Parando contêiner...${NC}"
        $COMPOSE_CMD down
        ;;
    logs)
        echo -e "${BLUE}Exibindo logs (CTRL+C para sair)...${NC}"
        $COMPOSE_CMD logs -f
        ;;
    restart)
        echo -e "${BLUE}Reiniciando contêiner...${NC}"
        $COMPOSE_CMD restart
        ;;
    *)
        echo -e "${BLUE}Uso: $0 {build|up|down|logs|restart}${NC}"
        echo -e "  build   - Constrói a imagem Docker"
        echo -e "  up      - Inicia o contêiner"
        echo -e "  down    - Para o contêiner"
        echo -e "  logs    - Exibe logs em tempo real"
        echo -e "  restart - Reinicia o contêiner"
        exit 1
esac

exit 0
