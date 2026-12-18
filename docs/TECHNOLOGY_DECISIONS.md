# Decisões Técnicas

Cada decisão traz as alternativas, o motivo e quando revisitá-la. Status: **Aceita**, **Proposta**
(será confirmada por medição no marco indicado) ou **Pendente** (depende do proprietário).

## TD-01 · Python 3.12 + uv: Aceita

- **Alternativas:** pip + venv; Poetry; Conda.
- **Motivo:** o `uv` instala o próprio Python no Windows, resolve dependências para todas as
  plataformas num `uv.lock` versionado (instalação reproduzível) e é muito mais rápido. O 3.12 foi
  escolhido porque o `kokoro` exige `<3.13`. O `requires-python` é `>=3.11,<3.13`.
- **Revisitar:** quando o kokoro e o ctranslate2 suportarem o 3.13.

## TD-02 · FastAPI, monólito modular: Aceita

- **Alternativas:** Flask (sem async nem WebSocket nativos); microserviços (complexidade operacional
  sem benefício para um usuário só).
- **Motivo:** async nativo (streaming do LLM, WebSocket), validação por Pydantic e OpenAPI.
- **Detalhe:** os middlewares são ASGI puros (não `BaseHTTPMiddleware`), para não quebrar streaming
  e WebSocket.

## TD-03 · STT: faster-whisper: Proposta (modelo escolhido no M1)

- **Alternativas:** openai-whisper (PyTorch, mais lento); whisper.cpp (bindings Python menos
  maduros); Vosk (precisão inferior em pt-BR).
- **Motivo:** melhor relação entre precisão e latência em GPU NVIDIA, com fallback para CPU int8 e
  VAD Silero embutido.
- **Critério do M1:** medir `large-v3-turbo`, `large-v3` e `medium` num conjunto fixo de frases em
  pt-BR (taxa de erro de palavras e latência) e escolher o modelo padrão. Fica configurável.
- **Verificado (2026-12-16):** o `ctranslate2` 4.9.3 para Windows traz kernels para `sm_86`
  (RTX 3060 do notebook) e `sm_120` (RTX 5060 Ti do desktop). Ele precisa de `cublas64_12.dll`
  e do cuDNN 9 completo, que vêm dos pacotes `nvidia-cublas-cu12` e `nvidia-cudnn-cu12` (grupo
  `cuda`, instalado por padrão). O Jarvis registra as pastas dessas DLLs antes de carregar o modelo.
- **Padrões:** `large-v3-turbo` em float16 na GPU e `small` em int8 na CPU. Um aquecimento na carga
  detecta falta de DLL e cai para a CPU com aviso, sem travar o assistente.
- **Risco:** CUDA em Blackwell (`sm_120`), agora reduzido pelo item acima. Ver o [RESEARCH_REPORT §2](RESEARCH_REPORT.md#2-hardware-duas-máquinas).

## TD-04 · LLM local: Ollama: Aceita

- **Alternativas:** llama.cpp server (mais controle, mais manutenção); vLLM (não roda nativo no
  Windows); LM Studio (proprietário).
- **Motivo:** instalação simples no Windows, CUDA própria, gestão de modelos e API de streaming.
- **Regra:** o modelo é escolhido entre os instalados (`/api/tags`), nunca fixado no código.
- **Integração:** API nativa `/api/chat` via `httpx` assíncrono, sem SDK extra.

## TD-05 · TTS: Aceita (Piper); Kokoro em avaliação

- **Decisão:** interface `TextToSpeech`. **O Piper é o padrão do M1** (leve, tempo real na CPU,
  4 vozes pt-BR). O **Kokoro** entra como segundo provedor, e a escolha final sai de um teste de
  audição em pt-BR.
- **Medido:** `piper-tts` 1.9.2 sintetiza a fala cerca de 30 vezes mais rápido que o tempo real na
  CPU (fator 0,03); cada voz carrega em cerca de 3,5 s. Com a resposta do LLM chegando aos poucos,
  a primeira frase começa a tocar antes de a resposta terminar.
- **Voz padrão: `pt_BR-cadu-medium`.** As vozes foram transcritas de volta pelo Whisper `small`
  em 6 frases (70 palavras). Faber e cadu empataram (erros reais de pronúncia: 2 a 3 palavras,
  quase todo o resto é número escrito por extenso contra algarismos); jeff foi a pior. O desempate
  é a licença: cadu é CC0 de ponta a ponta (dados e modelo-base), enquanto o modelo-base da faber
  foi treinado com outro conjunto de dados. A escolha final fica para o teste de audição.
- **Vozes fixadas por commit** (`JARVIS_TTS_VOICE_REVISION`), não pela branch `main`, para a voz
  e a licença não mudarem sem aviso. O nome da voz é validado antes de virar caminho ou URL.
- **Isolamento:** só `app/services/tts/piper_engine.py` importa o `piper_tts`. Trocar de motor,
  ou mover o Piper para um processo separado, não mexe no resto.
- **Por que não o Kokoro primeiro:** depende de PyTorch e transformers (vários GB; no Blackwell exige
  build CUDA 12.8). O Piper tira esse risco do caminho crítico do M1.
- **Licença:** o Piper atual é GPL-3.0. Ele é declarado como dependência e não é copiado. Se o
  Jarvis for distribuído com ele, o conjunto segue a GPL-3.0, o que é compatível com MIT ou
  Apache-2.0 (ver TD-12). A licença de cada voz é verificada no MODEL_CARD.
- **TTS na CPU por padrão:** deixa a VRAM para o STT e o LLM.

## TD-06 · Áudio: sounddevice (PortAudio/WASAPI): Proposta (M1)

- **Alternativas:** PyAudio (manutenção irregular); `pyaudiowpatch`; APIs nativas do Windows (sem
  portabilidade).
- **Motivo:** wheels com PortAudio incluído, callbacks em NumPy e acesso a WASAPI.
- **Cuidado:** no modo compartilhado do WASAPI, o dispositivo dita a taxa. Capturamos na taxa nativa
  e reamostramos para 16 kHz.

## TD-07 · VAD: Silero v6 do faster-whisper: Proposta (M1/M4)

Reaproveita o ONNX que já vem no faster-whisper, sem PyTorch e sem dependência nova.

## TD-08 · Wake word: openWakeWord: Proposta (M4)

Começa com o modelo pronto "hey jarvis" (CC BY-NC-SA, uso pessoal). "Jarvis" sozinho exige treinar
um modelo, o que fica para o M4.

## TD-09 · Frontend: React + TypeScript + Vite: Aceita (M1)

- **Em desenvolvimento:** o proxy do Vite encaminha `/api` ao backend, na mesma origem, sem
  precisar liberar CORS.
- **Em produção:** o FastAPI serve o build estático. Uma porta, uma origem.
- **Implementado no passo 6:** React 19, Vite 8, Vitest 5 e Testing Library. TypeScript fixado
  em 6.0, porque o typescript-eslint ainda não aceita o 7. Sem biblioteca de componentes, de
  estado ou de estilos: o estado é um reducer puro alimentado pelos eventos do servidor, e o tema
  é CSS próprio. Nada é carregado da internet (fontes do sistema), e o build não tem script nem
  estilo inline, o que permite a CSP `script-src 'self'; style-src 'self'`.
- **`frontend/dist` não é versionado:** compilar exige o Node.js LTS. Alternativa avaliada:
  versionar o build, o que dispensaria o Node, mas mistura artefato gerado com código e pede
  conferência a cada mudança.

## TD-10 · Persistência: SQLite + SQLAlchemy 2 + Alembic: Proposta (M2)

O ORM e as migrações desde o primeiro dia permitem migrar para PostgreSQL no M6 sem reescrever.
**Base vetorial (M3):** comparar Qdrant em modo local embutido (mesma API do servidor, o que
facilita a nuvem), Chroma e sqlite-vec (um arquivo só). A decisão será por medição.

## TD-11 · Logging com a biblioteca padrão: Aceita

Formatter JSON e ID de correlação em cerca de 80 linhas, sem `structlog`. Isso evita uma dependência
para algo pequeno.

## TD-12 · Licença do projeto: Pendente

O repositório está sem licença, o que equivale a **todos os direitos reservados**. Escolher a
licença é decisão do proprietário. Opções:

| Licença | Prós | Contras |
|---|---|---|
| **Apache-2.0** (recomendada) | Permissiva, com concessão de patentes; combina com GPL-3.0, openWakeWord e Kokoro | Exige NOTICE |
| MIT | A mais simples e permissiva | Sem cláusula de patentes |
| GPL-3.0 | Alinhada ao Piper; mantém derivados abertos | Restringe quem reutiliza |
| Nenhuma | Controle total | Ninguém pode legalmente reutilizar ou contribuir |

**Fato novo (passo 4 do M1):** o Piper é GPL-3.0 e traz o espeak-ng (também GPL-3.0), que
converte texto em fonemas. O Kokoro usa o mesmo espeak-ng para português. Ou seja, quase todo
caminho para uma boa voz local em pt-BR passa por GPL. Para uso pessoal, isso não muda nada. Para
**distribuir** o Jarvis com a voz, há dois caminhos:

1. Licenciar o Jarvis como **GPL-3.0**: mais simples, e compatível com tudo o que está planejado.
2. Manter **Apache-2.0** e rodar o Piper num **processo separado** (conversando por pipe ou
   socket, como faz o Wyoming no M7). O isolamento em `piper_engine.py` deixa essa mudança
   pequena.

Isto não é parecer jurídico; a decisão continua sendo do proprietário.

## TD-13 · Integração com o Echo Dot por protocolos padrão: Proposta (M7)

- **Decisão:** o Jarvis vai expor servidores **Wyoming** (STT e TTS) e um endpoint de chat **no
  estilo OpenAI**, que o TECHO5 já consome no modo "voice without Home Assistant".
- **Alternativas:** cliente próprio da API ESPHome falando com o `echod` (o Jarvis faria o papel do
  Home Assistant; mais trabalho e protocolo mais complexo); firmware próprio (alto risco, sem
  necessidade).
- **Motivo:** zero firmware, protocolos documentados, e o Jarvis continua independente do TECHO5.

## TD-14 · CI no GitHub Actions: Aceita

Matriz Windows e Ubuntu, `uv sync --locked`, ruff, mypy (strict) e pytest. As actions são fixadas
por SHA de commit, e o `GITHUB_TOKEN` só tem permissão de leitura.

## TD-15 · Configuração por máquina, sem modelos fixos: Aceita

- **Contexto:** o desenvolvimento usa um notebook com 6 GB de VRAM, e o uso definitivo será num
  desktop com 16 GB.
- **Decisão:** modelos de STT, LLM e TTS e os dispositivos de áudio são configurados por máquina
  (`.env`, não versionado), com padrões conservadores que funcionam em 6 GB. O sistema usa a GPU
  quando ela está disponível e cai para a CPU quando não está. A interface (M1) mostra o que está
  em uso de fato.
- **Alternativas:** perfis versionados por máquina (expõem nomes de hardware no repositório, sem
  ganho real); só os padrões do desktop (quebraria o desenvolvimento no notebook).

## TD-16 · LLM padrão sem raciocínio e prompt estável: Aceita

- **Contexto:** a primeira conversa real usou `qwen3:4b`, que no Ollama atual aponta para a
  variante que sempre raciocina. Foram 108 s de raciocínio em inglês antes da resposta, e o pedido
  para não raciocinar (`think: false`) foi ignorado.
- **Decisão:** o padrão é `qwen3:4b-instruct-2507-q4_K_M` (Apache-2.0), que responde direto e cabe
  junto com o STT em 6 GB. O raciocínio de qualquer modelo é separado da resposta, nunca entra no
  histórico e nunca é falado. As instruções do sistema não mudam durante a conversa; data e hora
  vão numa nota junto da pergunta nova, para o Ollama reaproveitar o cache do que já leu.
- **Alternativas:** escolher o primeiro modelo instalado (imprevisível: pegou o modelo que
  raciocina); `gemma3:4b` (bom em português, mas com termos de uso próprios, mais restritivos que a
  Apache-2.0); data e hora numa mensagem de sistema no meio da conversa (nem todo modelo aceita
  isso; o Gemma, por exemplo, pode descartá-la).
- **Revisar:** no desktop (16 GB), com um modelo maior, pelo mesmo teste de conversa.

## TD-17 · Canal em tempo real: WebSocket com Host, Origin e token: Aceita

- **Contexto:** a interface precisa receber o estado, o nível do microfone e a resposta em tempo
  real, e enviar comandos. O servidor só escuta neste computador, mas páginas de qualquer site
  abertas no navegador conseguem tentar falar com `127.0.0.1`. O login de usuário só chega no M2.
- **Decisão:** um WebSocket (`/api/ws`) com mensagens JSON validadas por Pydantic. Acesso em
  camadas: `Host` validado em toda requisição (contra *DNS rebinding*), `Origin` do WebSocket só da
  própria interface, e um token aleatório gerado a cada inicialização, lido em `GET /api/session`
  e exigido na primeira mensagem. Sem CORS. O protocolo WebSocket do uvicorn vem do pacote
  `websockets` (BSD-3-Clause).
- **Alternativas:** Server-Sent Events mais POST (dois canais, e os comandos POST precisariam da
  mesma proteção); token na URL do WebSocket (iria para logs e histórico); `uvicorn[standard]`
  (traz uvloop, httptools, watchfiles e outros sem necessidade); `wsproto` (funciona, mas o
  `websockets` é o padrão do uvicorn e o mais usado).
- **Revisar:** no M2, quando houver login, o token de sessão passa a vir da sessão autenticada.

## TD-18 · Trocar de voz com o Jarvis rodando: Aceita

- **Contexto:** o usuário quer trocar de voz, de velocidade e de pausa pela interface, a qualquer
  momento, sem reiniciar e sem quebrar uma resposta em andamento. Uma voz nova pode precisar ser
  baixada (63 MB) e leva segundos para carregar.
- **Decisão:**
  - O catálogo é fixo no servidor: as vozes em português conhecidas no commit fixado das vozes
    Piper, mais as já instaladas. O cliente só escolhe um nome do catálogo; o servidor nunca
    baixa um nome ou caminho vindo de fora.
  - A voz nova carrega numa thread enquanto a atual continua falando. Ela passa a valer na
    resposta seguinte: cada resposta guarda a voz, a velocidade e a pausa com que começou. Se a
    carga falhar, a voz atual fica. Pedidos feitos durante a carga não se acumulam: no fim, só o
    mais recente vale.
  - A velocidade vira um argumento de `synthesize` (antes era fixa na carga da voz), o que também
    serve para o Kokoro.
  - A pausa entre frases é silêncio inserido antes de cada frase, menos a primeira: a resposta
    não começa nem termina mais tarde.
  - A escolha fica em `data/preferences.json` (escrita atômica, lida como entrada não confiável).
    Ela vale mais que o `.env`, porque é a escolha mais recente do usuário. Se a voz salva não
    carregar, o Jarvis usa a do `.env` e avisa.
- **Alternativas:** reiniciar o servidor a cada troca (simples, mas interrompe tudo e recarrega
  Whisper e modelo); trocar no meio da resposta (frases em duas vozes); aceitar qualquer nome de
  voz do cliente (deixaria um site ou programa local mandar o servidor baixar arquivos);
  preferências em banco (o SQLite só chega no M2).
- **Revisar:** no M2, as preferências vão para o banco, por usuário.
