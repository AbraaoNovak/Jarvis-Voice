# Jarvis Voice

Assistente de voz pessoal, **local primeiro**, modular e seguro. Roda inteiramente no seu
computador Windows — microfone, alto-falantes, CPU e GPU — sem depender da Amazon, de servidores
externos ou de APIs pagas. Recursos em nuvem serão sempre opcionais.

> **Status: M0 — Pesquisa e Fundação concluída.** Ainda não há conversa por voz; ela chega no
> M1. Hoje o projeto tem a arquitetura documentada, o esqueleto do backend (FastAPI), um
> diagnóstico de ambiente e testes automatizados. Veja o [roteiro](docs/DEVELOPMENT_ROADMAP.md).

## Como vai funcionar (M1)

```
 Microfone ─▶ Captura (sounddevice) ─▶ STT (faster-whisper, GPU) ─▶ LLM (Ollama, local)
                                                                          │
 Alto-falantes ◀─ Reprodução ◀─ TTS (Piper / Kokoro, local) ◀────────────┘
```

Uma interface web local (React) mostra o estado real do microfone, a transcrição e a resposta, com
um botão de "apertar para falar".

## Início rápido (Windows 11, PowerShell)

Pré-requisitos: [Git](https://git-scm.com/download/win) e [uv](https://docs.astral.sh/uv/)
(o uv instala o Python 3.12 sozinho). Detalhes e solução de problemas em
[docs/INSTALLATION.md](docs/INSTALLATION.md).

```powershell
git clone https://github.com/AbraaoNovak/Jarvis-Voice.git
cd Jarvis-Voice
uv sync
uv run jarvis-doctor
```

O `jarvis-doctor` verifica Python, Git, GPU NVIDIA, CUDA, dispositivos de áudio e Ollama.

Para iniciar o backend (escuta apenas em `127.0.0.1:8765`):

```powershell
uv run jarvis
```

Em seguida abra <http://127.0.0.1:8765/api/health>.

## Documentação

| Documento | Conteúdo |
|---|---|
| [RESEARCH_REPORT](docs/RESEARCH_REPORT.md) | O que foi pesquisado: TECHO5, voz, IA, licenças |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Camadas, módulos e fluxo de dados |
| [TECHNOLOGY_DECISIONS](docs/TECHNOLOGY_DECISIONS.md) | Cada escolha técnica, alternativas e motivos |
| [SECURITY_MODEL](docs/SECURITY_MODEL.md) | Ameaças, fronteiras de confiança e controles |
| [DEVELOPMENT_ROADMAP](docs/DEVELOPMENT_ROADMAP.md) | Marcos M0–M7 e critérios de aceite |
| [THIRD_PARTY_COMPONENTS](docs/THIRD_PARTY_COMPONENTS.md) | Componentes de terceiros e licenças |
| [INSTALLATION](docs/INSTALLATION.md) | Instalação no Windows e solução de problemas |
| [USER_GUIDE](docs/USER_GUIDE.md) | Como usar |
| [CHANGELOG](docs/CHANGELOG.md) | Histórico de versões |

## Desenvolvimento

```powershell
uv run pytest            # testes
uv run ruff check .      # lint
uv run ruff format .     # formatação
uv run mypy              # tipos
```

Repositórios de referência (TECHO5, openWakeWord etc.) não são versionados aqui. Para baixá-los nos
commits auditados:

```powershell
uv run python scripts/fetch_references.py
```

## Segurança e privacidade

O servidor recusa iniciar fora de `127.0.0.1` sem autorização explícita, nenhum áudio bruto é
guardado por padrão e conteúdo de conversas não vai para os logs. Veja [SECURITY.md](SECURITY.md)
e [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).

## Licença

Ainda não definida pelo proprietário do projeto (veja a decisão pendente em
[TECHNOLOGY_DECISIONS](docs/TECHNOLOGY_DECISIONS.md#td-12--licença-do-projeto-pendente)). Até lá, todos os
direitos são reservados ao autor.

Jarvis não é afiliado à Amazon. Echo e Alexa são marcas da Amazon.com, Inc.
