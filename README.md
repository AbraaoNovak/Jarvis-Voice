# Jarvis Voice

Assistente de voz pessoal, **local primeiro**, modular e seguro. Roda inteiramente no seu
computador Windows — microfone, alto-falantes, CPU e GPU — sem depender da Amazon, de servidores
externos ou de APIs pagas. Recursos em nuvem serão sempre opcionais.

> **Status: M1 — Primeira Conversa Local, em andamento.** Já funcionam, cada um testado no
> computador de desenvolvimento: microfone e alto-falante, reconhecimento de fala na GPU, conversa
> com a IA local (Ollama) e resposta falada (Piper). O orquestrador liga tudo num ciclo de voz
> completo, no terminal (`jarvis-talk`) e numa interface web local, com troca de voz, velocidade e
> pausa na hora. Veja o [roteiro](docs/DEVELOPMENT_ROADMAP.md).

## Como vai funcionar (M1)

```
 Microfone ─▶ Captura (sounddevice) ─▶ STT (faster-whisper, GPU) ─▶ LLM (Ollama, local)
                                                                          │
 Alto-falantes ◀─ Reprodução ◀─ TTS (Piper / Kokoro, local) ◀────────────┘
```

Uma interface web local (React) mostra o estado real do microfone, a transcrição e a resposta, com
um botão de "apertar para falar".

## Início rápido (Windows 11, PowerShell)

Pré-requisitos: [Git](https://git-scm.com/download/win), [uv](https://docs.astral.sh/uv/)
(o uv instala o Python 3.12 sozinho) e, para compilar a interface, o
[Node.js LTS](https://nodejs.org/). Detalhes e solução de problemas em
[docs/INSTALLATION.md](docs/INSTALLATION.md).

```powershell
git clone https://github.com/AbraaoNovak/Jarvis-Voice.git
cd Jarvis-Voice
uv sync
uv run jarvis-doctor
```

O `jarvis-doctor` verifica Python, Git, GPU NVIDIA, CUDA, dispositivos de áudio e Ollama.

Compile a interface (uma vez, e de novo quando ela mudar) e inicie o Jarvis, que escuta apenas
em `127.0.0.1:8765`:

```powershell
cd frontend; npm ci; npm run build; cd ..
uv run jarvis
```

Em seguida abra <http://127.0.0.1:8765>. O servidor carrega microfone, reconhecimento de fala,
voz e modelo em segundo plano; a página mostra quando o Jarvis está pronto.

### Testar cada parte

| Comando | O que testa |
|---|---|
| `uv run jarvis-mic-test` | Microfone e alto-falante |
| `uv run jarvis-stt-test` | Reconhecimento de fala (Whisper) |
| `uv run jarvis-chat` | Conversa por texto com a IA local |
| `uv run jarvis-tts-test` | Voz do Jarvis (Piper) |
| `uv run jarvis-chat --speak` | Conversa com a resposta falada |
| `uv run jarvis-talk` | Ciclo completo: fale (Enter para começar e parar), ouça a resposta |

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
cd frontend; npm run check   # interface: tipos, lint e testes
cd frontend; npm run dev     # interface com recarga automática (com uv run jarvis rodando)
```

Repositórios de referência (TECHO5, openWakeWord etc.) não são versionados aqui. Para baixá-los nos
commits auditados:

```powershell
uv run python scripts/fetch_references.py
```

## Segurança e privacidade

O servidor recusa iniciar fora de `127.0.0.1` sem autorização explícita e recusa pedidos com
`Host` desconhecido. O WebSocket só aceita a própria interface e exige um token novo a cada
inicialização. Nenhum áudio bruto é guardado por padrão e conteúdo de conversas não vai para os
logs. Veja [SECURITY.md](SECURITY.md)
e [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).

## Licença

Ainda não definida pelo proprietário do projeto (veja a decisão pendente em
[TECHNOLOGY_DECISIONS](docs/TECHNOLOGY_DECISIONS.md#td-12--licença-do-projeto-pendente)). Até lá, todos os
direitos são reservados ao autor.

Jarvis não é afiliado à Amazon. Echo e Alexa são marcas da Amazon.com, Inc.
