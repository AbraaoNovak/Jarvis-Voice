# Arquitetura

## 1. Princípios

1. **Local primeiro.** Tudo funciona offline no Windows. A nuvem é um provedor opcional, que você
   liga explicitamente.
2. **Monólito modular.** Um único processo Python com serviços bem separados. É simples de instalar
   e depurar, e cada serviço pode virar um processo à parte depois, se for preciso.
3. **Provedores atrás de interfaces.** STT, TTS, LLM, wake word e fonte de áudio são `Protocol`s.
   Trocar o Piper pelo Kokoro, ou o Ollama por uma API na nuvem, não mexe na lógica de negócio.
4. **O backend é a fonte da verdade.** A interface só exibe estado real (nível do microfone, fase do
   pipeline) e envia comandos. Permissões são sempre verificadas no backend.
5. **Criar só o que tem propósito.** Os diretórios abaixo surgem no marco que os usa.

## 2. Visão geral

```
┌──────────────────────────── Computador Windows ─────────────────────────────┐
│                                                                             │
│  Navegador ── React + TS (Vite) ──── REST /api/*  ·  WebSocket /api/ws ──┐  │
│                                                                          │  │
│  ┌───────────────────────── Backend FastAPI (127.0.0.1) ──────────────────▼┐ │
│  │ api/        rotas finas: validação, auth, serialização                   │ │
│  │ core/       config · logging · middleware (Host, headers, request ID)    │ │
│  │ services/                                                                 │ │
│  │   assistant/ orquestrador (máquina de estados) · eventos · event bus     │ │
│  │   audio/    fontes (microfone local, satélite) · reprodução · níveis     │ │
│  │   stt/      Protocol SpeechToText  → FasterWhisper                       │ │
│  │   tts/      Protocol TextToSpeech  → Piper · Kokoro                      │ │
│  │   ai/       Protocol ChatModel     → Ollama · (nuvem opcional) · router  │ │
│  │   wakeword/ Protocol WakeWordDetector → openWakeWord           (M4)      │ │
│  │   memory/ knowledge/ tools/ security/                          (M2–M5)   │ │
│  │ database/   SQLite (SQLAlchemy + Alembic)                      (M2)      │ │
│  │ diagnostics/ checagens de ambiente (CLI e painel)                        │ │
│  └───────────────┬──────────────────────────┬────────────────────────────┘ │
│        sounddevice (WASAPI)          HTTP local                             │
│        microfone / alto-falantes     Ollama :11434 (GPU)                    │
└─────────────────────────────────────────────────────────────────────────────┘
                    ▲  (fase 4, opcional)
                    │  Wyoming STT/TTS + chat estilo OpenAI
            Echo Dot 4 com TECHO5 (satélite)
```

## 3. Pipeline de voz (M1)

Máquina de estados do orquestrador (`app/services/assistant/orchestrator.py`). Cada transição
gera um evento, entregue a todos os clientes (WebSocket da interface, `jarvis-talk`):

```
LOADING ─▶ IDLE ─start_listening─▶ LISTENING ─stop_listening─▶ TRANSCRIBING ─▶ THINKING ─▶ SPEAKING ─▶ IDLE
 │           ▲      (ou o limite de gravação)                                    ▲
 ▼           └── erro · cancel · clear · fala vazia                ask (texto) ──┘
UNAVAILABLE      start_listening durante uma resposta: interrompe e volta a ouvir (barge-in)
```

- **Um comando por vez.** Os comandos passam por uma trava, então dois clientes nunca abrem duas
  gravações. A parte lenta de uma resposta (transcrever, gerar, falar) roda numa tarefa à parte,
  o "turno", que qualquer comando novo interrompe na hora: a voz para no mesmo bloco de áudio, e
  a conexão com o Ollama é fechada, o que para a geração.
- **Resposta interrompida não é lembrada.** Ela termina com `answer` marcado `interrupted: true` e
  fica fora do histórico.
- **Funciona pela metade em vez de não funcionar.** Microfone com reconhecimento, voz e modelo
  carregam em paralelo e independentes (`components.py`). Sem microfone, o Jarvis responde
  perguntas escritas; sem voz, só escreve; com o Ollama fechado, avisa e tenta de novo na próxima
  pergunta. Os motivos chegam no evento `ready`, em `warnings`.
- **Gravação sem fala não chega ao modelo:** silêncio total (microfone mudo), menos de 0,3 s ou
  transcrição vazia viram um erro `no_speech` com uma dica.

- **Captura:** o backend abre o microfone escolhido com `sounddevice` na taxa nativa, converte para
  mono e reamostra para 16 kHz em `float32`. Os níveis RMS e de pico (~20 por segundo) vão para a
  interface, para medir o microfone de verdade.
- **Uma thread só para o PortAudio.** Toda chamada ao PortAudio (inicializar, listar, abrir,
  iniciar e fechar streams) roda numa thread dedicada. O PortAudio não é thread-safe, e no
  Windows o WASAPI usa objetos COM presos à thread que o inicializou. Os callbacks de áudio
  continuam nas threads do próprio PortAudio.
- **Áudio fica em memória.** Nenhuma gravação vai para o disco, a menos que você ative a retenção.
- **STT:** faster-whisper com `language="pt"` e o VAD Silero embutido, para cortar o silêncio.
- **LLM:** streaming do Ollama pela API nativa (`/api/chat`). Os tokens aparecem na tela conforme
  chegam. O raciocínio (`think`) fica desligado para responder rápido; o modelo fica carregado por
  `JARVIS_LLM_KEEP_ALIVE` (10 min) para a próxima pergunta não pagar a carga. O histórico enviado é
  limitado (8 turnos, 12 mil caracteres) para caber no contexto e manter a latência.
- **O Jarvis só diz que faz o que faz.** As instruções listam, a partir de `CAPABILITIES` e
  `UNAVAILABLE` em `prompts.py`, o que ele consegue fazer e o que não acessa. Ao ganhar uma
  ferramenta (M5), o item muda de lista, e o que ele diz sobre si mesmo acompanha.
- **Raciocínio nunca é resposta.** O provider entrega o raciocínio como `ThinkingDelta`, separado do
  `TextDelta`, venha ele no campo `thinking` do Ollama ou escrito no texto entre `<think>` e
  `</think>`. O evento final (`ChatCompleted`) traz a resposta limpa, que é a única guardada no
  histórico e, no passo 4, a única falada.
- **TTS:** o texto é dividido em frases enquanto chega do LLM. Cada frase é sintetizada numa thread
  e tocada assim que fica pronta, enquanto a próxima já é sintetizada (*pipelining*, fila de até 4
  frases). A primeira fala sai logo depois da primeira frase, e não da resposta inteira. Antes de
  falar, o texto perde links, markdown e emojis. O Piper roda na CPU, cerca de 30 vezes mais
  rápido que a fala, e deixa a VRAM para o STT e o LLM.
- **Interrupção:** `cancel`, uma pergunta nova ou falar por cima cancelam o turno (LLM e TTS),
  param a reprodução e descartam as frases na fila.

### Protocolo do WebSocket `/api/ws`

Mensagens JSON com um campo `type`. Os comandos são validados com rigor (campos extras, tipos
errados e tipos desconhecidos são recusados, sem ecoar o conteúdo).

| Do cliente | Campos | Efeito |
|---|---|---|
| `hello` | `token` | Primeira mensagem, obrigatória em até 5 s |
| `start_listening` / `stop_listening` | | Grava / para e responde |
| `ask` | `text` (1 a 2000 caracteres) | Pergunta escrita |
| `cancel` | | Interrompe o que estiver em andamento |
| `clear` | | Esquece a conversa |
| `set_voice` | `voice`: um `id` da lista de vozes | Troca de voz a partir da próxima resposta |
| `set_speech` | `speed` (0,5 a 2), `pause_seconds` (0 a 1) | Velocidade e pausa entre frases |
| `preview_voice` | | Fala uma frase de exemplo (fora da conversa) |

| Do Jarvis | Campos |
|---|---|
| `state` | `state`: `loading`, `idle`, `listening`, `transcribing`, `thinking`, `speaking`, `unavailable` |
| `ready` | `voice_input`, `voice_output`, `model`, dispositivos, modelo de fala, `warnings` |
| `voice_settings` | `voice`, `pending` (voz carregando), `speed`, `pause_seconds`, `voices` (nome, sotaque, qualidade, instalada, licença, tamanho) |
| `level` | `rms_dbfs`, `peak_dbfs` do microfone real, cerca de 20 por segundo, só ouvindo |
| `question` | `text`, `source` (`voice` ou `text`) |
| `answer_delta` | `text`: pedaço da resposta enquanto é gerada |
| `answer` | `text` (vale sobre os pedaços), tempos, `interrupted` |
| `error` | `code` (`audio`, `stt`, `ai`, `tts`, `no_speech`, `not_ready`, `invalid`, `internal`), `message` em português |
| `cleared` | |

Ao conectar, o cliente recebe o estado atual (`state`, `ready`, `voice_settings` e o motivo de
indisponibilidade, se houver). Cada cliente tem uma fila própria e limitada: um cliente lento perde só níveis do
microfone; se fosse perder outro evento, a conexão é fechada (código 1013) para ele reconectar e
receber o estado de novo.

### Quem pode falar com o Jarvis

O servidor escuta só neste computador, mas qualquer página aberta no navegador pode tentar
alcançá-lo. São quatro barreiras, em ordem:

1. **`Host`** (`HostValidationMiddleware`, em HTTP e WebSocket): só `127.0.0.1`, `localhost`, `::1`
   e o endereço configurado. Bloqueia *DNS rebinding*, em que um domínio de ataque passa a apontar
   para `127.0.0.1`.
2. **`Origin`:** o navegador sempre o envia num WebSocket. Só a própria interface é aceita
   (`http://127.0.0.1:8765`, `http://localhost:8765`, o servidor do Vite em desenvolvimento e
   `JARVIS_ALLOWED_ORIGINS`). Programas locais não enviam `Origin` e seguem para o passo 3.
3. **Token de sessão:** aleatório (256 bits) a cada inicialização, lido em `GET /api/session` e
   comparado em tempo constante. Outros sites não conseguem ler essa resposta (não há CORS), e a
   rota recusa pedidos marcados como de outro site.
4. **Limites:** quadros de até 64 KiB no uvicorn e mensagens de até 8 mil caracteres no Jarvis
   (fecha com 1009), 4 conexões (1013), 10 comandos inválidos (1008).

### Por que o microfone é capturado no backend, e não no navegador

| | Backend (`sounddevice`) ✅ | Navegador (`getUserMedia`) |
|---|---|---|
| Escolher o dispositivo do Windows | Sim, todos os dispositivos | Limitado |
| Wake word com a interface fechada (M4) | Sim | Não |
| Mesmo modelo do satélite Echo Dot | Sim: "fonte de áudio" plugável | Não |
| Acesso remoto | Precisa de outro transporte | Funciona com HTTPS |

A fonte de áudio é uma interface (`AudioSource`). O navegador, ou um satélite, pode virar outra
implementação depois, sem mudar o orquestrador.

## 4. Camadas e dependências

```
api  ──▶  services  ──▶  core
 │           │
 └──▶ schemas (Pydantic)   providers concretos só são criados em main.py (composição)
```

- `api/` não contém lógica de negócio. `services/` não conhece HTTP.
- Providers são injetados no orquestrador, que recebe interfaces e não classes concretas. Os testes
  usam fakes.
- `core/` não importa nada de `services/` ou `api/`.

## 5. Estrutura atual (M1 em andamento)

```
app/
  main.py              fábrica create_app() e entry point `jarvis`
  core/config.py       Settings (pydantic-settings, prefixo JARVIS_), trava de exposição de rede
  core/logging_config.py  logs JSON/console com correlation ID (só stdlib)
  core/middleware.py   ASGI puro: validação do Host, X-Request-ID, headers de segurança, latência
  api/health.py        GET /api/health
  api/audio.py         GET /api/audio/devices
  api/assistant.py     GET /api/session e WebSocket /api/ws (Origin, token, limites)
  services/audio/      backend.py   único módulo que usa sounddevice (PortAudio)
                       devices.py   listagem (WASAPI no Windows) e escolha por nome
                       capture.py   push-to-talk em memória, saída 16 kHz mono float32
                       playback.py  reprodução interrompível, com volume
                       dsp.py       nível (dBFS), mono, reamostragem (só NumPy)
  services/stt/        base.py            contrato SpeechToText e Transcript
                       whisper_engine.py  faster-whisper, GPU com fallback para CPU
                       cuda.py            registra as DLLs cuBLAS e cuDNN no Windows
  services/ai/         base.py            contrato ChatModel, mensagens e eventos de streaming
                       ollama.py          provider Ollama (/api/chat em NDJSON, escolha do modelo)
                       prompts.py         instruções do assistente em pt-BR, data e hora locais
                       conversation.py    histórico limitado por turnos e caracteres
                       reasoning.py       separa o raciocínio (<think>) da resposta, em streaming
  services/tts/        base.py            contrato TextToSpeech e SpeechAudio
                       piper_engine.py    Piper na CPU (único módulo que importa o piper_tts)
                       voices.py          vozes: caminho, download por commit fixo, licença
                       library.py         catálogo de vozes, escolha salva (voz, ritmo, pausa)
                       sentences.py       divide o texto em frases enquanto chega; limpa para fala
                       speaker.py         sintetiza a próxima frase enquanto a atual toca; parar;
                                          voz, velocidade e pausa novas valem na próxima resposta
  services/audio/wav.py                   grava WAV só quando o usuário pede
  services/assistant/  orchestrator.py    máquina de estados, turnos, interrupção
                       components.py      carrega microfone+STT, voz e LLM em paralelo, sem falhar tudo
                       events.py          eventos e comandos (Pydantic, uniões discriminadas)
                       bus.py             entrega eventos a cada cliente, com fila limitada
                       voice.py           troca de voz em segundo plano; a mais recente vence
                       errors.py          falhas viram eventos de erro em português
  core/preferences.py  data/preferences.json: escolhas do usuário, escrita atômica
  diagnostics/         `jarvis-doctor`, `jarvis-mic-test`, `jarvis-stt-test`, `jarvis-chat`,
                       `jarvis-tts-test`, `jarvis-talk`
  services/system/     gpu.py             uso da GPU (nvidia-smi), com cache de 2 s
  api/system.py        GET /api/system
frontend/              interface (React 19 + TypeScript + Vite), compilada para frontend/dist
  src/api/             protocol.ts (espelho dos eventos; teste de contrato no Python),
                       connection.ts (token, WebSocket, reconexão)
  src/state/           jarvis.ts (estado da tela derivado só dos eventos), hooks
  src/components/      botão de falar, conversa, medidor, sistema, atividade
tests/unit, tests/integration
scripts/fetch_references.py   baixa as referências nos commits auditados
references/manifest.toml      lista auditada de repositórios de referência
```

## 6. Configuração

Uma única classe `Settings`, validada na inicialização. As fontes, em ordem de precedência, são:
variáveis de ambiente `JARVIS_*`, depois `.env`, depois os padrões. Valores inválidos impedem a
inicialização com mensagem clara. Segredos nunca têm valor padrão.

## 7. Observabilidade

- Cada requisição recebe um ID de correlação (`X-Request-ID`), presente em todos os logs dela.
- Log de latência por requisição (método, rota e status; **sem query string**). Do M1 em diante,
  também os tempos de STT, LLM e TTS e o uso de VRAM.
- **Conteúdo de conversas nunca vai para o log** por padrão.

## 8. Evolução prevista

| Fase | Mudança | Por que a arquitetura aguenta |
|---|---|---|
| M2 | SQLite e memória | Repositórios atrás de interfaces; Alembic desde o início |
| M3 | Base vetorial | `knowledge/` isolado; vetor e metadados com IDs estáveis |
| M6 | PostgreSQL e LLM na nuvem | SQLAlchemy abstrai o banco; `ChatModel` abstrai o provedor |
| M7 | Echo Dot como satélite | Nova `AudioSource` mais servidores Wyoming e OpenAI-compat. O núcleo não muda |
